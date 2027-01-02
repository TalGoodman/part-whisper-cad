"""The whole check: strength and printing, decided together.

Owner: engineering-checks.
"""

from __future__ import annotations

import base64
import importlib
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np

from part_whisper.built_part import BuiltPart, Triangles
from part_whisper.checks import printing, words
from part_whisper.checks.fem import Array, CalculationError
from part_whisper.checks.materials import MATERIALS
from part_whisper.checks.printing import DIRECTIONS, Overhang, PrintModel
from part_whisper.checks.shared import shares_of_load
from part_whisper.checks.solid import (
    Inside,
    Surface,
    distance_to_triangles,
    match_faces,
    read_surface,
    wall_thickness,
)
from part_whisper.checks.stress import (
    MESH_AGREEMENT,
    StressCase,
    prepare,
    verdict_for,
)
from part_whisper.contracts import (
    CheckSettings,
    ChecksResult,
    PrintResult,
    Problem,
    RequirementRow,
    StressField,
    StressResult,
    Verdict,
    WeakSpot,
)

log = logging.getLogger(__name__)

GENERAL_REASON = "Something in the calculation went wrong. The part itself can still be fine."
LARGEST_FACTOR = 1000.0
CALCULATION_SECONDS = 140.0
"""After this time no calculation goes on, and the ones that are done count. The app ends a check
after 180 seconds, and then there would be no result at all."""


class CouldNotCheck(Exception):
    """The message is the reason shown to the user."""


class ProgressGuard:
    """Passes the progress on. An error raised by the receiver means "stop" and is never hidden."""

    def __init__(self, tell: Callable[[float, str], None]) -> None:
        self._tell = tell
        self.stop: BaseException | None = None

    def __call__(self, share: float, text: str) -> None:
        try:
            self._tell(share, text)
        except BaseException as error:
            self.stop = error
            raise

    def reason(self, error: Exception) -> str:
        """Plain words for an error, without any detail of this computer."""
        if self.stop is not None:
            raise self.stop
        if isinstance(error, (CouldNotCheck, CalculationError)):
            return str(error)
        if isinstance(error, MemoryError):
            return "The part is too large or has too many details for the memory of this computer."
        log.error("a check failed: %s", type(error).__name__, exc_info=error)
        return GENERAL_REASON


@dataclass(slots=True)
class Printing:
    model: PrintModel
    mesh: Triangles
    views: list[Overhang]
    thinnest: float | None


def run_checks(
    part: BuiltPart, settings: CheckSettings, progress: Callable[[float, str], None]
) -> ChecksResult:
    started = time.perf_counter()
    tell = ProgressGuard(progress)
    needs = part.recipe.requirements
    data = MATERIALS[needs.material]
    tell(0.02, "Reading the part")

    surface: Surface | None = None
    case: StressCase | None = None
    reason: str | None = None
    try:
        part = own_faces(part)
        surface = read_surface(part.solid)
        case = stress_case(part, surface, settings)
        if case is not None:
            case.deadline = started + CALCULATION_SECONDS
            tell(0.1, "Calculating the stress")
            case.calculate()
            tell(0.3, "Looking for thin walls that could give way to the side")
            check_buckling(case, tell)
    except Exception as error:
        case, reason = None, tell.reason(error)
    if case is not None:
        tell(0.4, "Calculating again with smaller elements")
        try:
            case.calculate()
        except Exception as error:
            tell.reason(error)  # the first calculation still counts, and is shown as uncertain

    tell(0.65, "Checking six print directions")
    view: Printing | None = None
    print_reason: str | None = None
    if data.printed:
        try:
            view = look_at_printing(part, surface, settings)
        except Exception as error:
            print_reason = tell.reason(error)

    chosen = choose(view, case, settings, needs.no_supports)
    if case is not None and case.difference(_up(chosen, case, view)) > MESH_AGREEMENT:
        tell(0.7, "The two calculations differ, so a third one follows")
        try:
            case.calculate()
            chosen = choose(view, case, settings, needs.no_supports)
        except Exception as error:
            tell.reason(error)  # the first two calculations still count

    tell(0.95, "Writing the results")
    up = _up(chosen, case, view)
    if case is not None:
        try:
            stress = _stress_result(part, case, up, chosen if view else None)
        except Exception as error:
            stress = _no_stress(part, "could_not_check", tell.reason(error))
    elif needs.special_use is not None:
        stress = _no_stress(part, "not_rated", words.special_use_notice(needs.special_use))
    else:
        stress = _no_stress(part, "could_not_check", reason or GENERAL_REASON)
    stress.print_direction = DIRECTIONS[chosen][1] if view and chosen is not None else None
    stress.seconds = round(time.perf_counter() - started, 2)

    if not data.printed:
        printed = PrintResult(
            recipe_hash=part.recipe_hash,
            status="not_printed",
            headline="Not printed",
            reason=f"Parts of {data.label} are machined or welded, not printed. How well this "
            "shape can be made that way was not checked.",
        )
    elif view is None or chosen is None:
        printed = PrintResult(
            recipe_hash=part.recipe_hash,
            status="could_not_check",
            headline=words.HEADLINES["could_not_check"],
            reason=print_reason or GENERAL_REASON,
        )
    else:
        printed = _print_result(part, view, case, chosen, settings)
    tell(1.0, "Done")
    return ChecksResult(
        recipe_hash=part.recipe_hash,
        stress=stress,
        printing=printed,
        rows=_rows(part, stress, printed),
    )


# ------------------------------------------------------------------------------ strength


def required_factor(part_printed: bool, settings: CheckSettings) -> float:
    return settings.safety_factor_plastic if part_printed else settings.safety_factor_metal


def own_faces(part: BuiltPart) -> BuiltPart:
    """The part with held and loaded faces that end where their own feature ends.

    Faces of two features that lie flush are one large face in the finished part. Holding or
    loading all of it would make the part look far stronger than it is.
    """
    geometry = importlib.import_module("part_whisper.geometry")
    separate = getattr(geometry, "separate_faces", None)
    if separate is None:
        return part
    try:
        return separate(part)
    except geometry.FaceError as error:
        raise CouldNotCheck(str(error)) from error


def stress_case(part: BuiltPart, surface: Surface, settings: CheckSettings) -> StressCase | None:
    recipe = part.recipe
    needs = recipe.requirements
    if needs.special_use is not None:
        return None
    if needs.load is None:
        raise CouldNotCheck(
            "No load is given for this part. Say in the chat what it has to hold, and the strength "
            "check starts."
        )
    if not recipe.faces.fixed:
        raise CouldNotCheck("It is not known where the part is held.")
    if not recipe.faces.load:
        raise CouldNotCheck("It is not known where the load pulls at the part.")
    numbers = match_faces(part.solid, part.named_faces)
    held = sorted({i for name in recipe.faces.fixed for i in numbers.get(name, [])})
    loaded = sorted({i for name in recipe.faces.load for i in numbers.get(name, [])})
    if not held:
        raise CouldNotCheck("Nothing is left of the face where the part is held.")
    if not loaded:
        raise CouldNotCheck("Nothing is left of the face where the load pulls.")
    if set(held) >= set(loaded):
        raise CouldNotCheck("The load pulls at the same face that is held, so nothing can bend.")
    if set(held) & set(loaded):
        raise CouldNotCheck(
            "A part of the area where the load pulls is also held, so it is not clear what has to "
            "carry the load."
        )
    required = required_factor(MATERIALS[needs.material].printed, settings)
    return prepare(part.solid, surface, held, loaded, needs.load, needs.material, required)


def check_buckling(case: StressCase, tell: ProgressGuard) -> None:
    """After a failure, buckling stays in the list of what was not checked, and a result that looks
    good is uncertain."""
    try:
        case.calculate_buckling()
    except Exception as error:
        tell.reason(error)


def _up(chosen: int | None, case: StressCase | None, view: Printing | None) -> Array | None:
    """The print direction for the strength. Without a print check, the weakest one counts."""
    if case is None or not case.material.printed:
        return None
    if view is not None and chosen is not None:
        return np.array(DIRECTIONS[chosen][1])
    return min((np.array(up) for _, up, _ in DIRECTIONS[::2]), key=case.factor)


def _no_stress(part: BuiltPart, verdict: Verdict, reason: str) -> StressResult:
    material = part.recipe.requirements.material
    return StressResult(
        recipe_hash=part.recipe_hash,
        verdict=verdict,
        headline=words.HEADLINES[verdict],
        reason=reason,
        material=material,
        not_checked=words.not_checked(material, loose=_stands_loose(part)),
    )


def _stress_result(
    part: BuiltPart,
    case: StressCase,
    up: Array | None,
    chosen: int | None,
) -> StressResult:
    surface = case.surface
    needs = part.recipe.requirements
    data = case.material
    factor, material_factor = case.factor(up), case.strength_factor(up)
    if not np.isfinite(factor):
        raise CalculationError("The stress calculation did not reach a result.")
    if case.neck_too_narrow:
        # The stress is not known. A wall that gives way far too early is shown all the same,
        # because nothing else can make the part better.
        if case.buckling is None or verdict_for(case.buckling, case.required) != "likely_too_weak":
            raise CalculationError(
                "The part has a place that is too narrow for this calculation, and the load goes "
                "through it."
            )
        factor, material_factor = case.buckling, max(material_factor, case.buckling)
    verdict = verdict_for(factor, case.required)
    buckles = factor < material_factor or case.neck_too_narrow
    factor, material_factor = min(factor, LARGEST_FACTOR), min(material_factor, LARGEST_FACTOR)
    difference = case.difference(up)
    doubts = []
    if len(case.results) < 2:
        doubts.append("only one calculation was possible for this part.")
    elif difference > MESH_AGREEMENT:
        doubts.append(
            "calculations with larger and smaller elements differ by more than "
            f"{MESH_AGREEMENT:.0%}. The less favourable result is shown."
        )
    if case.buckling is None and verdict != "likely_too_weak":
        doubts.append(
            "it could not be calculated if a thin wall gives way to the side (buckling). That can "
            "happen long before the material breaks."
        )

    # The mesh with the higher stress shows the weakest spot, the finest mesh gives the picture.
    result = source = case.results[-1]
    if difference > MESH_AGREEMENT:
        source = max(case.results[-2:], key=lambda result: case.worst(result, up)[0])
    _, place = case.worst(source, up)
    spot, state = source.points[place], source.stress[place : place + 1]
    strength = case.governing_strength(state, up)
    judged = strength / material_factor
    everywhere = case.used(result.solution.node_stress, up) * strength
    peak = float(max(everywhere.max(), judged))

    moved = np.linalg.norm(result.solution.displacement, axis=1)
    bending = float(moved.max())
    size = np.ptp(surface.points, axis=0)
    if buckles and case.buckling_spot is not None:
        spot = case.buckling_spot
    share = ((spot - surface.points.min(axis=0)) / np.maximum(size, 1e-9)).tolist()
    near, kind = _near(part, surface, case, spot)
    weak = WeakSpot(
        position=_vector(spot),
        sentence=words.buckling_sentence(share)
        if buckles
        else words.weak_sentence(part.recipe, near, share),
        suggestion=words.suggestion(
            part.recipe,
            near,
            "buckling" if buckles else kind,
            data,
            verdict == "looks_ok",
            _wall_at(surface, spot),
        ),
    )
    reason = _verdict_reason(verdict, factor, case.required, _printed(case, chosen))
    shares = shares_of_load(part, case)
    if shares and needs.load is not None:
        reason = " ".join(filter(None, (reason, words.shared_load_text(needs.load, shares))))
    if _held_with_holes(part, case):
        reason = " ".join(filter(None, (reason, words.HELD_WITH_HOLES)))
    return StressResult(
        recipe_hash=part.recipe_hash,
        verdict=verdict,
        uncertain=bool(doubts),
        headline=words.HEADLINES[verdict],
        reason=reason,
        material=needs.material,
        load_n=round(float(np.linalg.norm(case.force)), 3),
        safety_factor=round(factor, 3),
        required_factor=case.required,
        judged_stress=round(judged, 4),
        peak_stress=round(peak, 4),
        strength=strength,
        max_bending_mm=round(bending, 5),
        weak_spot=weak,
        warnings=_warnings(part, case, result, peak, judged, everywhere, bending, doubts),
        not_checked=words.not_checked(
            needs.material, case.buckling is not None, _stands_loose(part)
        ),
        mesh_elements=case.elements,
        mesh_difference=round(difference, 4) if len(case.results) > 1 else None,
        field=_field(result, everywhere, max(judged, strength / case.required), bending, size),
    )


def _verdict_reason(
    verdict: Verdict, factor: float, required: float, printed: str | None
) -> str | None:
    """The verdict in one or two sentences. `printed` is the print direction that it holds for."""
    when = f" when it is {printed}" if printed else ""
    if verdict == "looks_ok":
        if printed is None:
            return None
        return (
            f"It has {words.times(factor)} times the strength it needs for this load{when}, and "
            f"{required:g} times is wanted. Printed in another direction, it can be much weaker."
        )
    if verdict == "borderline":
        return (
            f"It has {words.times(factor)} times the strength it needs for this load{when}, but "
            f"{required:g} times is wanted. Make it stronger before you rely on it."
        )
    return (
        f"It has only {words.times(factor)} times the strength it needs for this load{when}, and "
        f"{required:g} times is wanted. Expect it to break or to bend for good."
        if factor >= 1
        else f"The load is higher than what the part can take{when}. Expect it to break."
    )


def _printed(case: StressCase, chosen: int | None) -> str | None:
    """For example "printed lying on its left side". None for metal."""
    if not case.material.printed:
        return None
    return f"printed {DIRECTIONS[chosen][2]}" if chosen is not None else "printed in any direction"


def _held_with_holes(part: BuiltPart, case: StressCase) -> bool:
    """Does a held face have a hole in it, for a screw for example?"""
    inside = Inside(part.solid)
    for number in case.held:
        face = case.surface.faces[number]
        for wire in face.innerWires():
            # Behind a hole there is nothing. Behind a pillar that stands on the face there is.
            middle = wire.Center()
            behind = middle - face.normalAt(middle) * 0.05
            if not inside(np.array(behind.toTuple())):
                return True
    return False


def _stands_loose(part: BuiltPart) -> bool:
    """A part that is held only at its underside, without any hole there, just stands."""
    held = [f for name in part.recipe.faces.fixed for f in part.named_faces.get(name, [])]
    return bool(held) and all(
        face.geomType() == "PLANE" and face.normalAt().z < -0.99 and not face.innerWires()
        for face in held
    )


def _wall_at(surface: Surface, spot: Array) -> float:
    """How thick the wall is at a place, in mm."""
    places, thickness = wall_thickness(surface)
    if not len(places):
        return float(np.ptp(surface.points, axis=0).min())
    nearest = np.argsort(np.linalg.norm(places - spot, axis=1))[:8]
    return float(thickness[nearest].min())


def _near(
    part: BuiltPart, surface: Surface, case: StressCase, spot: Array
) -> tuple[list[str], Literal["inner_corner", "held_edge"] | None]:
    """Names of the faces next to the weakest spot, and the kind of sharp edge there."""
    reach = float(np.clip(0.5 * case.thinnest, 1.0, 3.0))
    names = {
        number: name
        for name, numbers in match_faces(part.solid, part.named_faces).items()
        for number in numbers
    }
    found = []
    for number in range(len(surface.faces)):
        if number in names:
            triangles = surface.corners[surface.face == number]
            away = float(distance_to_triangles(spot[None], triangles)[0])
            if away <= reach:
                found.append((away, names[number]))
    kind, nearest = None, np.inf
    for zone in case.zones:
        away = np.linalg.norm(zone.points - spot, axis=1)
        close = int(np.argmin(away))
        limit = max(1.5 * zone.radius[close], min(0.6 * zone.thickness[close], 4.0))
        if away[close] <= limit and away[close] < nearest:
            kind, nearest = zone.kind, away[close]
    return [name for _, name in sorted(found)], kind


def _warnings(
    part: BuiltPart,
    case: StressCase,
    result: Any,
    peak: float,
    judged: float,
    everywhere: Array,
    bending: float,
    doubts: list[str],
) -> list[str]:
    needs = part.recipe.requirements
    warnings = []
    if needs.material == "PLA" and needs.load is not None and needs.load.constant:
        warnings.append(words.CREEP_PLA)
    warnings += [f"Uncertain: {doubt}" for doubt in doubts]
    if peak > 1.2 * judged:
        spot = result.solution.nodes[int(np.argmax(everywhere))]
        zones = [(np.linalg.norm(z.points - spot, axis=1).min(), z.kind) for z in case.zones]
        kind = min(zones)[1] if zones else "inner_corner"
        where = (
            "at a sharp inner corner"
            if kind == "inner_corner"
            else "at the edge where the part is held"
        )
        advice = (
            f" {words.fillet_text(_wall_at(case.surface, spot), part.recipe).capitalize()} there "
            "spreads the stress."
            if kind == "inner_corner"
            else " In reality the wall and the screws give way a little, which lowers it."
        )
        warnings.append(
            f"Right {where} the calculation shows {peak:.1f} MPa. This single value grows with "
            f"every finer calculation, so it does not count for the result.{advice}"
        )
    if bending > 0.5 * case.thinnest:
        bends, walls = (words.length_text(v, part.recipe) for v in (bending, case.thinnest))
        warnings.append(
            f"The part bends {bends}, which is a lot for walls of {walls}. "
            "The calculation is made for small bending, so the numbers are less exact."
        )
    if case.material.note:
        warnings.append(case.material.note)
    return warnings


def _field(result: Any, everywhere: Array, top: float, bending: float, size: Array) -> StressField:
    used, triangles = np.unique(result.outline, return_inverse=True)
    wanted = 0.1 * float(size.max()) / max(bending, 1e-9)
    steps = np.array([1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000])
    exaggeration = float(steps[np.argmin(np.abs(np.log(steps / max(wanted, 1.0))))])
    return StressField(
        positions=_pack(result.solution.nodes[used], "<f4"),
        indices=_pack(triangles.reshape(-1), "<u4"),
        stress=_pack(everywhere[used], "<f4"),
        displacement=_pack(result.solution.displacement[used], "<f4"),
        excluded=_pack(result.left_out[used], "u1"),
        vertex_count=len(used),
        triangle_count=len(result.outline),
        color_max=round(float(top), 4),
        suggested_exaggeration=exaggeration,
    )


def _pack(values: Any, kind: str) -> str:
    return base64.b64encode(np.ascontiguousarray(values).astype(kind).tobytes()).decode("ascii")


def _vector(point: Array) -> tuple[float, float, float]:
    x, y, z = (round(float(value), 3) for value in point)
    return x, y, z


# ------------------------------------------------------------------------------ printing


def _triangles(part: BuiltPart) -> Triangles:
    """The same triangles as in the 3D view, so that their numbers fit."""
    return importlib.import_module("part_whisper.geometry").triangulate(part)


def look_at_printing(part: BuiltPart, surface: Surface | None, settings: CheckSettings) -> Printing:
    mesh = _triangles(part)
    model = printing.read_model(part.solid, mesh)
    views = [printing.look_from(model, up, settings.printer) for _, up, _ in DIRECTIONS]
    thinnest = None
    if surface is not None:
        _, thickness = wall_thickness(surface)
        thinnest = float(thickness.min()) if len(thickness) else None
    return Printing(model, mesh, views, thinnest)


def _strengths(
    case: StressCase | None,
) -> tuple[list[float | None], list[Verdict | None]]:
    """Safety factor and verdict for each of the six directions."""
    if case is None:
        return [None] * 6, [None] * 6
    factors: list[float | None] = []
    for _, up, _ in DIRECTIONS[::2]:
        factors += [case.factor(np.array(up))] * 2
    return factors, [verdict_for(f, case.required) if f else None for f in factors]


def choose(
    view: Printing | None, case: StressCase | None, settings: CheckSettings, no_supports: bool
) -> int | None:
    if view is None:
        return None
    factors, verdicts = _strengths(case)
    spares = _spares(factors, case)
    return min(
        range(len(DIRECTIONS)),
        key=lambda i: printing.rank(
            view.views[i], settings.printer, verdicts[i], spares[i], no_supports
        ),
    )


def _spares(factors: list[float | None], case: StressCase | None) -> list[float | None]:
    """Safety factor divided by the wanted one."""
    return [None if f is None or case is None else f / case.required for f in factors]


def _print_result(
    part: BuiltPart,
    view: Printing,
    case: StressCase | None,
    chosen: int,
    settings: CheckSettings,
) -> PrintResult:
    printer = settings.printer
    factors, verdicts = _strengths(case)
    spares = _spares(factors, case)
    best = view.views[chosen]
    thin = view.thinnest
    problems: list[Problem] = []
    status: Literal["ok", "warning", "not_possible"] = "ok"
    headline, reason = "Prints without supports", None
    if best.needs_supports:
        status, headline = "warning", "Needs supports"
        reason = _why_supports(part, view, best, printer.overhang_deg)
        if part.recipe.requirements.no_supports:
            problems.append(
                Problem(
                    level="warning",
                    code="needs_supports",
                    message=_avoid_supports(part, view, best),
                )
            )
    if thin is not None and thin < printer.min_wall_mm - 1e-3:
        wall, least = (words.length_text(v, part.recipe) for v in (thin, printer.min_wall_mm))
        message = f"The thinnest wall is {wall}. At least {least} is wanted."
        problems.append(Problem(level="warning", code="thin_wall", message=message))
        if thin < printer.nozzle_mm - 1e-3:
            status, headline = "not_possible", "Too thin to print"
            reason = (
                f"The thinnest wall is {wall}, but one printed line is already "
                f"{words.length_text(printer.nozzle_mm, part.recipe)} wide."
            )
        elif status == "ok":
            status, headline, reason = "warning", "Thin walls", message
    if best.stand.could_fall:
        text = [reason, _falls_over(part, best)]
        other = printing.firmer(chosen, view.views, verdicts, printer)
        if other is not None:
            there, here = factors[other], factors[chosen]
            pair = None if there is None or here is None else (there, here)
            text.append(words.firmer_text(DIRECTIONS[other][2], pair))
        reason = " ".join(filter(None, text))
        if status == "ok":
            status, headline = "warning", "Could fall over"
    if not printing.fits(best, printer):
        status, headline = "not_possible", "Too large for the printer"
        size = " x ".join(f"{s:.0f}" for s in np.ptp(view.model.points, axis=0))
        bed = " x ".join(f"{s:g}" for s in printer.bed_mm)
        reason = f"The part is {size} mm large and does not fit into the printer ({bed} mm)."
        problems.append(Problem(level="error", code="too_large", message=reason))
    return PrintResult(
        recipe_hash=part.recipe_hash,
        status=status,
        headline=headline,
        reason=reason,
        chosen=DIRECTIONS[chosen][0],
        explanation=printing.explain(chosen, view.views, verdicts, spares, printer),
        directions=[
            printing.direction_result(
                i, view.views[i], printer, None if f is None else min(f, LARGEST_FACTOR)
            )
            for i, f in enumerate(factors)
        ],
        thinnest_wall_mm=None if thin is None else round(thin, 3),
        overhang_triangles=_pack(best.triangles, "<u4"),
        problems=problems,
    )


def _hanging_faces(view: Printing, best: Overhang) -> list[str]:
    """Names of the faces that need supports, the largest area first."""
    areas: dict[str, float] = {}
    for triangle in best.triangles:
        name = view.mesh.face_names[view.mesh.triangle_faces[triangle]]
        areas[name] = areas.get(name, 0.0) + float(view.model.areas[triangle])
    return [name for name in sorted(areas, key=lambda n: -areas[n]) if name]


def _why_supports(part: BuiltPart, view: Printing, best: Overhang, angle: float) -> str:
    if not len(best.triangles):
        return "A part of it starts in the air, with nothing below it."
    spoken = [words.face_words(part.recipe, name) for name in _hanging_faces(view, best)]
    where = next((text for text in spoken if text), None)
    place = f", mostly at {where}" if where else ""
    return (
        f"{best.area:.0f} mm² of the surface lean over by more than {angle:g} degrees{place}. "
        "Plastic printed there would sag."
    )


def _falls_over(part: BuiltPart, view: Overhang) -> str:
    """The warning with the numbers of this print direction, and what helps."""
    stand = view.stand
    return words.falls_over_text(
        part.recipe,
        height=view.height,
        # Round parts are measured on flat triangles, so more digits would mean nothing.
        width=round(stand.width, 1),
        area=round(stand.area) or stand.area,
        brim=stand.useful_brim,
        tall=stand.too_tall,
        leans=stand.leans,
        brim_is_enough=stand.brim <= printing.LARGEST_BRIM,
    )


def _avoid_supports(part: BuiltPart, view: Printing, best: Overhang) -> str:
    """What to change in the design, because the result text must not change instead."""
    kinds = []
    for name in _hanging_faces(view, best):
        try:
            kinds.append(part.recipe.feature(name.partition(".")[0]).type)
        except KeyError:
            continue
    if "rib" in kinds:
        advice = "move the rib to a side edge, or make it as wide as the part"
    elif kinds and kinds[0] in ("hole", "slot"):
        advice = "make the opening smaller, or turn it so that it points up"
    elif kinds and kinds[0] == "pocket":
        advice = "make the recess narrower or less deep"
    else:
        advice = "give the surfaces that hang over a slope of 45 degrees"
    return f"You asked for a part without supports. To get there, {advice}."


# ---------------------------------------------------------------------------------- rows


def _rows(part: BuiltPart, stress: StressResult, printed: PrintResult) -> list[RequirementRow]:
    needs = part.recipe.requirements
    rows = []
    if needs.load is not None:
        status: Any = {
            "looks_ok": "warning" if stress.uncertain else "met",
            "borderline": "warning",
            "likely_too_weak": "not_met",
        }.get(stress.verdict, "could_not_check")
        got = stress.headline + (" (uncertain)" if stress.uncertain else "")
        label = next((d.label for d in printed.directions if d.id == printed.chosen), None)
        printed_how = f" when it is printed {label}" if label else ""
        if stress.safety_factor is not None and stress.max_bending_mm is not None:
            got += (
                f": {words.times(stress.safety_factor)} times the strength it needs{printed_how}, "
                f"bends {words.length_text(stress.max_bending_mm, part.recipe)}"
            )
        rows.append(
            RequirementRow(
                id="load",
                asked=words.load_text(needs.load),
                got=got,
                status=status,
                detail=stress.reason or f"Wanted: {stress.required_factor:g} times the strength.",
                target=stress.required_factor,
                measured=stress.safety_factor,
            )
        )
    if needs.no_supports and printed.status != "not_printed":
        direction = next((d for d in printed.directions if d.id == printed.chosen), None)
        if direction is None:
            row = ("Could not check", "could_not_check", printed.reason)
        elif not direction.fits_printer:
            row = ("Does not fit into the printer", "not_met", printed.reason)
        elif direction.needs_supports:
            advice = next((p.message for p in printed.problems if p.code == "needs_supports"), None)
            row = (f"Needs supports under {direction.overhang_mm2:.0f} mm²", "not_met", advice)
        elif printed.status == "not_possible":
            row = (printed.headline, "not_met", printed.reason)
        else:
            row = (f"No supports needed, printed {direction.label}", "met", printed.explanation)
        rows.append(
            RequirementRow(
                id="no_supports",
                asked="3D-printable without supports",
                got=row[0],
                status=row[1],  # type: ignore[arg-type]
                detail=row[2],
                target=0.0,
                measured=None if direction is None else direction.overhang_mm2,
            )
        )
    return rows
