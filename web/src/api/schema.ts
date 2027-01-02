// Written by tools/types.ts from openapi.json. Do not edit.

export interface AppSettings {
  ask_above_usd: number
  base_url: string
  checks: CheckSettings
  language: "en" | "de" | "he" | null
  model: string
  price_input_usd: number | null
  price_output_usd: number | null
  provider: "none" | "ollama" | "anthropic" | "openai_compatible"
}

/** A circular arc through `via` to `to`. */
export interface ArcTo {
  kind: "arc"
  to: (number | string)[]
  via: (number | string)[]
}

/** A box. `at` is the centre of the bottom of its outer box. */
export interface Block {
  at: (number | string)[]
  id: string
  operation: "add" | "cut"
  size: (number | string)[]
  type: "block"
}

/** A raised round pillar on a flat face, with an optional hole in its centre. */
export interface Boss {
  at: ((number | string)[])[]
  diameter: number | string
  height: number | string
  hole_depth: number | string | null
  hole_diameter: number | string | null
  id: string
  on: string
  type: "boss"
}

export interface BuildResult {
  build_seconds: number
  dimensions: DimensionLine[]
  measurements: Measurements | null
  mesh: SurfaceMesh | null
  ok: boolean
  problems: Problem[]
  recipe_hash: string
  rows: RequirementRow[]
  weight_g: number | null
}

/** Cuts edges at 45 degrees. */
export interface Chamfer {
  edges: (EdgesBetween | EdgesAround | EdgesAlong)[]
  id: string
  size: number | string
  type: "chamfer"
}

export interface ChatMessage {
  role: "user" | "assistant"
  text: string
}

export interface ChatRequest {
  answers: Record<string, string>
  confirmed_usd: number | null
  cost_confirmed: boolean
  history: ChatMessage[]
  message: string
  recipe: Recipe | null
}

/** Exactly one of these happens: a new recipe, questions, a refusal, or a cost question. */
export interface ChatResult {
  action: "none" | "make_lighter"
  alternative: string | null
  changed_parameters: string[]
  changed_requirements: string[]
  kind: "recipe" | "questions" | "not_understood" | "out_of_scope" | "confirm_cost" | "error"
  message: string
  questions: Question[]
  recipe: Recipe | null
  usage: Usage | null
}

export interface CheckSettings {
  printer: PrinterSettings
  safety_factor_metal: number
  safety_factor_plastic: number
}

/** Strength and printing are decided together, because they share the print direction. */
export interface ChecksResult {
  printing: PrintResult
  recipe_hash: string
  rows: RequirementRow[]
  stress: StressResult
}

export interface Choice {
  id: string
  label: string
}

/** Repeats earlier features around an axis through `center`. The count includes the original. */
export interface CircularPattern {
  angle: number | string
  axis: "x" | "y" | "z"
  center: (number | string)[]
  count: number | string
  id: string
  of: string[]
  type: "circular_pattern"
}

/** A round bar or disc. `at` is the centre of the bottom of its outer box. */
export interface Cylinder {
  at: (number | string)[]
  axis: "x" | "y" | "z"
  diameter: number | string
  id: string
  length: number | string
  operation: "add" | "cut"
  type: "cylinder"
}

/** One dimension, drawn on the model and tied to a slider. */
export interface DimensionLine {
  end: [number, number, number]
  faces: string[]
  kind: "linear" | "diameter" | "radius" | "count"
  label: string
  measured: number
  offset_direction: [number, number, number]
  parameter: string | null
  start: [number, number, number]
}

/** A size the user asked for. It is always compared with the finished part. */
export interface DimensionRequirement {
  at_least: number | string | null
  at_most: number | string | null
  label: string
  measure: MeasureSize | MeasureDistance | MeasureDiameter | MeasureRadius | MeasureSpacing | MeasureToFace | MeasureDepth | MeasureExtent | MeasureLeg | MeasureCount
  said: string | null
  target: number | string | null
  tolerance: number
}

/** All straight outer edges of one feature that run along an axis. */
export interface EdgesAlong {
  axis: "x" | "y" | "z"
  feature: string
  kind: "along"
}

/** All edges of one named face. */
export interface EdgesAround {
  face: string
  kind: "around"
}

/** The edges that two named faces share. */
export interface EdgesBetween {
  faces: string[]
  kind: "between"
}

/** Every error the server sends, in words for the user. */
export interface ErrorMessage {
  code: string
  message: string
}

export interface Example {
  info: ExampleInfo
  recipe: Recipe
  recorded_chat: RecordedStep[]
}

export interface ExampleInfo {
  category: string
  description: string
  has_recorded_chat: boolean
  id: string
  name: string
}

/** A drawn outline pushed along the third axis, from `offset` to `offset + length`. */
export interface Extrude {
  id: string
  length: number | string
  offset: number | string
  operation: "add" | "cut"
  outline: Outline
  plane: "xy" | "xz" | "yz"
  type: "extrude"
}

/** Names for the faces that matter for the checks. */
export interface FaceRoles {
  fixed: string[]
  load: string[]
}

export interface FeedbackLinks {
  anonymous_url: string | null
  github_url: string
  version: string
}

/** Rounds edges. */
export interface Fillet {
  edges: (EdgesBetween | EdgesAround | EdgesAlong)[]
  id: string
  radius: number | string
  type: "fillet"
}

export interface HTTPValidationError {
  detail: ValidationError[]
}

export interface Health {
  ready: boolean
  version: string
}

/** A round hole into a flat face. `at` lists positions from the centre of that face. */
export interface Hole {
  at: ((number | string)[])[]
  depth: number | string | "through"
  diameter: number | string
  for_screw: "M2" | "M2.5" | "M3" | "M4" | "M5" | "M6" | "M8" | "M10" | null
  head_angle: number | string
  head_depth: number | string | null
  head_diameter: number | string | null
  id: string
  on: string
  style: "plain" | "countersunk" | "counterbored"
  type: "hole"
}

/** Hollows out everything built so far and leaves walls. `open` faces are removed. */
export interface Hollow {
  id: string
  open: string[]
  type: "hollow"
  wall: number | string
}

/** Slow work. The browser asks for it again until it is done. */
export interface Job {
  checks: ChecksResult | null
  id: string
  kind: "checks" | "lighter"
  lighter: LighterResult | null
  message: string
  progress: number
  recipe_hash: string
  state: "waiting" | "running" | "done" | "failed" | "cancelled"
}

export interface KeyInput {
  address: string
  key: string
}

/** The result of the search for a lighter version. */
export interface LighterResult {
  after_g: number | null
  before_g: number
  changes: string[]
  explanation: string
  found: boolean
  passed: number
  recipe: Recipe | null
  tried: number
}

export interface LineTo {
  kind: "line"
  to: (number | string)[]
}

/** Repeats earlier features in a row or a grid. Counts include the original. */
export interface LinearPattern {
  axis: "x" | "y" | "z"
  count: number | string
  id: string
  of: string[]
  second_axis: "x" | "y" | "z" | null
  second_count: number | string
  second_spacing: number | string
  spacing: number | string
  type: "linear_pattern"
}

/** What the part must hold. Give either a mass or a force. */
export interface LoadRequirement {
  area: "outer_third" | "whole_face"
  constant: boolean
  direction: number[]
  force_n: number | null
  mass_kg: number | null
  said: string | null
  source: "user" | "standard" | "assumed"
}

/** How many times a feature is found in the finished part. */
export interface MeasureCount {
  feature: string
  kind: "count"
}

/** Depth of a pocket, slot or blind hole. */
export interface MeasureDepth {
  feature: string
  kind: "depth"
}

/** Diameter of a hole, cylinder or boss. */
export interface MeasureDiameter {
  feature: string
  kind: "diameter"
  part: "main" | "head" | "hole"
}

/** Distance between two parallel flat faces, for example a wall thickness. */
export interface MeasureDistance {
  between: string[]
  kind: "distance"
}

/** Full length or width of a slot or a pocket. A pocket has its length along U. */
export interface MeasureExtent {
  direction: "length" | "width"
  feature: string
  kind: "extent"
}

/** Length of a rib along the first or the second of the two faces it stands on. */
export interface MeasureLeg {
  along: "first" | "second"
  feature: string
  kind: "leg"
}

/** Radius of a fillet, or size of a chamfer. */
export interface MeasureRadius {
  feature: string
  kind: "radius"
}

/** Outer size of the finished part along one axis. */
export interface MeasureSize {
  axis: "x" | "y" | "z"
  kind: "size"
}

/** Distance between the centres of two positions of one feature (counted from 1). */
export interface MeasureSpacing {
  feature: string
  first: number
  kind: "spacing"
  second: number
}

/** Distance from the centre of one position of a feature to a flat face. */
export interface MeasureToFace {
  face: string
  feature: string
  kind: "to_face"
  position: number
}

export interface MeasuredHole {
  axis: [number, number, number]
  depth: number
  diameter: number
  feature: string
  head_diameter: number | null
  position: [number, number, number]
  through: boolean
}

/** Read from the finished solid, never from the recipe. */
export interface Measurements {
  area_mm2: number
  center_of_mass: [number, number, number]
  holes: MeasuredHole[]
  parameters: Record<string, number>
  size: [number, number, number]
  solid_count: number
  valid: boolean
  volume_mm3: number
  watertight: boolean
}

/** Copies earlier features to the other side of a plane, and keeps the original. */
export interface Mirror {
  id: string
  of: string[]
  offset: number | string
  plane: "xy" | "xz" | "yz"
  type: "mirror"
}

/** A closed outline. The last point is joined to `start` by a straight line. */
export interface Outline {
  segments: (LineTo | ArcTo)[]
  start: (number | string)[]
}

/** One slider. `source` "user" means "you said so" and locks the value for AI edits. */
export interface Parameter {
  group: string
  id: string
  label: string
  max: number
  measure: MeasureSize | MeasureDistance | MeasureDiameter | MeasureRadius | MeasureSpacing | MeasureToFace | MeasureDepth | MeasureExtent | MeasureLeg | MeasureCount | null
  min: number
  source: "user" | "standard" | "assumed"
  step: number
  unit: "mm" | "deg" | "count"
  value: number
}

/** A rectangular recess in a flat face. */
export interface Pocket {
  at: ((number | string)[])[]
  corner_radius: number | string
  depth: number | string | "through"
  id: string
  on: string
  size: (number | string)[]
  type: "pocket"
}

export interface PrintDirection {
  bed_contact_mm2: number
  could_fall: boolean
  fits_printer: boolean
  height_mm: number
  id: "x+" | "x-" | "y+" | "y-" | "z+" | "z-"
  label: string
  needs_supports: boolean
  overhang_mm2: number
  strength_factor: number | null
  up: [number, number, number]
}

export interface PrintResult {
  chosen: string | null
  directions: PrintDirection[]
  explanation: string | null
  headline: string
  overhang_triangles: string | null
  problems: Problem[]
  reason: string | null
  recipe_hash: string
  status: "ok" | "warning" | "not_possible" | "could_not_check" | "not_printed"
  thinnest_wall_mm: number | null
}

export interface PrinterSettings {
  bed_mm: [number, number, number]
  bridge_mm: number
  min_wall_mm: number
  nozzle_mm: number
  overhang_deg: number
  unsupported_hole_mm: number
}

/** Something the user should know, in plain words. */
export interface Problem {
  code: string
  feature: string | null
  level: "info" | "warning" | "error"
  message: string
  parameter: string | null
}

/** L, U or T profile. `at` is the centre of the bottom of its outer box. l: a wall at the back and a floor. u: a floor, a left and a right wall. t: a floor and a wall in the middle of the depth. */
export interface Profile {
  at: (number | string)[]
  depth: number | string
  height: number | string
  id: string
  shape: "l" | "u" | "t"
  thickness: number | string
  type: "profile"
  width: number | string
}

export interface ProviderStatus {
  message: string
  models: string[]
  provider: "none" | "ollama" | "anthropic" | "openai_compatible"
  reachable: boolean
}

/** A multiple-choice question for something essential. At most two per description. */
export interface Question {
  choices: Choice[]
  id: string
  text: string
}

/** One solid part. See docs/RECIPE.md for the coordinate rules and the face names. */
export interface Recipe {
  assumptions: string[]
  display_unit: "mm" | "in"
  faces: FaceRoles
  features: (Block | Cylinder | Profile | Extrude | Revolve | Hole | Slot | Pocket | Boss | Rib | Fillet | Chamfer | Hollow | LinearPattern | CircularPattern | Mirror)[]
  name: string
  parameters: Parameter[]
  requirements: Requirements
  schema_version: 1
  summary: string
}

export interface RecipeRequest {
  recipe: Recipe
}

/** One step of a recorded chat. It is always shown as recorded. */
export interface RecordedStep {
  action: "none" | "make_lighter"
  changed_parameters: string[]
  message: string
  recipe: Recipe
  reply: string
}

/** A view of the part, drawn by the browser. */
export interface ReportPicture {
  png: string
  title: string
}

export interface ReportRequest {
  language: "en" | "de" | "he"
  pictures: ReportPicture[]
  recipe: Recipe
}

/** One row of "What you asked for / what you got". */
export interface RequirementRow {
  asked: string
  detail: string | null
  got: string
  id: string
  measured: number | null
  status: "met" | "warning" | "not_met" | "could_not_check" | "checking"
  target: number | null
}

export interface Requirements {
  dimensions: DimensionRequirement[]
  load: LoadRequirement | null
  material: "PLA" | "PETG" | "ABS" | "AL6061" | "S235"
  material_source: "user" | "standard" | "assumed"
  max_size: number[] | null
  no_supports: boolean
  screws: ScrewRequirement[]
  special_use: "holds_people" | "vehicle" | "climbing" | "pressure" | "lifting" | "medical" | null
}

/** A drawn outline turned around an axis. Outline points are [radius, position on axis]. */
export interface Revolve {
  angle: number | string
  axis: "x" | "y" | "z"
  id: string
  operation: "add" | "cut"
  outline: Outline
  type: "revolve"
}

/** A triangular stiffener in the corner between two flat faces at a right angle. `legs` are its lengths along the first and the second face. `offset` moves it along the corner line, measured from the middle of the corner. */
export interface Rib {
  between: string[]
  id: string
  legs: (number | string)[]
  offset: number | string
  thickness: number | string
  type: "rib"
}

export interface SavePartRequest {
  picture: string | null
  recipe: Recipe
  size_mm: number[] | null
  version: number | null
}

export interface SavedPart {
  info: SavedPartInfo
  recipe: Recipe
}

/** A line in the list of saved parts. Size and picture are from the moment of saving. */
export interface SavedPartInfo {
  description: string
  display_unit: "mm" | "in"
  has_picture: boolean
  id: string
  name: string
  saved_at: string
  size_mm: number[] | null
  version: number
}

export interface SavedParts {
  limit: number
  parts: SavedPartInfo[]
  problems: string[]
}

export interface ScrewRequirement {
  count: number
  holes: string[]
  said: string | null
  size: "M2" | "M2.5" | "M3" | "M4" | "M5" | "M6" | "M8" | "M10"
}

/** What the browser may see. Keys are never sent back, only whether one is stored that will be used with these settings. */
export interface SettingsView {
  ask_above_usd: number
  base_url: string
  checks: CheckSettings
  has_key: Record<string, boolean>
  language: "en" | "de" | "he" | null
  model: string
  other_key_address: string | null
  price_input_usd: number | null
  price_output_usd: number | null
  provider: "none" | "ollama" | "anthropic" | "openai_compatible"
}

/** A long hole with round ends. `length` is the full length, ends included. */
export interface Slot {
  angle: number | string
  at: ((number | string)[])[]
  depth: number | string | "through"
  id: string
  length: number | string
  on: string
  type: "slot"
  width: number | string
}

/** Colors and bending for the 3D view. Arrays are base64, little endian. */
export interface StressField {
  color_max: number
  displacement: string
  excluded: string
  indices: string
  positions: string
  stress: string
  suggested_exaggeration: number
  triangle_count: number
  vertex_count: number
}

export interface StressResult {
  field: StressField | null
  headline: string
  judged_stress: number | null
  load_n: number | null
  material: "PLA" | "PETG" | "ABS" | "AL6061" | "S235"
  max_bending_mm: number | null
  mesh_difference: number | null
  mesh_elements: number[]
  not_checked: string[]
  peak_stress: number | null
  print_direction: [number, number, number] | null
  reason: string | null
  recipe_hash: string
  required_factor: number | null
  safety_factor: number | null
  seconds: number
  strength: number | null
  uncertain: boolean
  verdict: "looks_ok" | "borderline" | "likely_too_weak" | "could_not_check" | "not_rated"
  warnings: string[]
  weak_spot: WeakSpot | null
}

/** Triangles for the 3D view. Arrays are base64, little endian. */
export interface SurfaceMesh {
  edge_segment_count: number
  edges: string
  face_names: string[]
  indices: string
  positions: string
  triangle_count: number
  triangle_faces: string
  vertex_count: number
}

export interface Texts {
  texts: string[]
}

/** English texts of earlier answers, for an interface in another language. */
export interface TextsRequest {
  language: "en" | "de" | "he"
  texts: string[]
}

export interface Usage {
  estimated_usd: number | null
  input_tokens: number
  model: string
  output_tokens: number
  provider: "ollama" | "anthropic" | "openai_compatible" | "recorded"
  seconds: number
}

export interface ValidationError {
  ctx: Record<string, unknown>
  input: unknown
  loc: (string | number)[]
  msg: string
  type: string
}

export interface WeakSpot {
  position: [number, number, number]
  sentence: string
  suggestion: string
}
