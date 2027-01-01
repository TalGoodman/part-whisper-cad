# What a part can be made of

A part is a list of features. Each one below has a picture, the lines of the recipe that make it,
and a small example that you can read as a whole. Sizes in quotes, such as `"width"`, are sliders of
the example. All examples are built and measured in the tests.

The rules for recipes are in [RECIPE.md](RECIPE.md).

## Basic shapes

A part starts with one of these, or with an outline of your own. Later ones can be added to it. When
`operation` is `cut`, a block, a cylinder or an outline is taken away instead.

### Block

![Riser block](features/block.webp)

A box. Use it for plates, blocks and feet.

```json
{"id": "body", "type": "block", "size": ["width", "depth", "height"]}
```

[Riser block: the whole recipe](features/block.json)

### Cylinder

![Round bar](features/cylinder.webp)

A round bar or a disc. `axis` says in which direction it points.

```json
{"id": "bar", "type": "cylinder", "diameter": "diameter", "length": "length", "axis": "x"}
```

[Round bar: the whole recipe](features/cylinder.json)

### L profile

![Corner bracket](features/profile_l.webp)

A wall at the back and a floor in one piece. Use it for brackets and corners.

```json
{
  "id": "body", "type": "profile", "shape": "l", "width": "width", "depth": "depth",
  "height": "height", "thickness": "thickness"
}
```

[Corner bracket: the whole recipe](features/profile_l.json)

### U profile

![Cable channel](features/profile_u.webp)

A floor with a wall on both sides. Use it for channels and guides.

```json
{
  "id": "body", "type": "profile", "shape": "u", "width": "width", "depth": "depth",
  "height": "height", "thickness": "thickness"
}
```

[Cable channel: the whole recipe](features/profile_u.json)

### T profile

![Divider](features/profile_t.webp)

A floor with a wall in its middle. Use it for dividers and stands.

```json
{
  "id": "body", "type": "profile", "shape": "t", "width": "width", "depth": "depth",
  "height": "height", "thickness": "thickness"
}
```

[Divider: the whole recipe](features/profile_t.json)

## Your own outline

For shapes that are not in the list above. The outline is closed by itself: a straight line leads
from the last point back to the first one.

### Outline pushed along a line

![Door wedge](features/extrude.webp)

Draw the outline of one side, and give its length. Use it for wedges and for everything that looks
the same along its whole length.

```json
{
  "id": "body", "type": "extrude", "plane": "yz",
  "outline": {
    "start": ["-length / 2", 0],
    "segments": [
      {"kind": "line", "to": ["length / 2", 0]},
      {"kind": "line", "to": ["length / 2", "height"]},
      {"kind": "line", "to": ["-length / 2", "tip"]}
    ]
  },
  "length": "width", "offset": "-width / 2"
}
```

[Door wedge: the whole recipe](features/extrude.json)

### Outline with an arc

![Pipe cradle](features/extrude_arc.webp)

An outline can have round parts. An arc goes through the point `via` and ends at `to`.

```json
{
  "id": "body", "type": "extrude", "plane": "xz",
  "outline": {
    "start": ["-width / 2", 0],
    "segments": [
      {"kind": "line", "to": ["width / 2", 0]},
      {"kind": "line", "to": ["width / 2", "height"]},
      {"kind": "line", "to": ["pipe / 2", "height"]},
      {"kind": "arc", "via": [0, "height - pipe / 2"], "to": ["-pipe / 2", "height"]},
      {"kind": "line", "to": ["-width / 2", "height"]}
    ]
  },
  "length": "depth", "offset": "-depth / 2"
}
```

[Pipe cradle: the whole recipe](features/extrude_arc.json)

### Outline that is cut away

![V-block](features/extrude_cut.webp)

Any outline can also be a groove or an opening. This groove holds a round bar.

```json
{
  "id": "groove", "type": "extrude", "operation": "cut", "plane": "xz",
  "outline": {
    "start": [0, "height - groove"],
    "segments": [
      {"kind": "line", "to": ["groove", "height"]},
      {"kind": "line", "to": ["-groove", "height"]}
    ]
  },
  "length": "depth", "offset": "-depth / 2"
}
```

[V-block: the whole recipe](features/extrude_cut.json)

### Outline turned around an axis

![Spool](features/revolve.webp)

Draw half of the cross-section, and it is turned around the axis. Use it for knobs, spools and
wheels. The points are the distance from the axis and the height.

```json
{
  "id": "body", "type": "revolve", "axis": "z",
  "outline": {
    "start": ["bore / 2", 0],
    "segments": [
      {"kind": "line", "to": ["outer / 2", 0]},
      {"kind": "line", "to": ["outer / 2", "rim"]},
      {"kind": "line", "to": ["core / 2", "rim"]},
      {"kind": "line", "to": ["core / 2", "height - rim"]},
      {"kind": "line", "to": ["outer / 2", "height - rim"]},
      {"kind": "line", "to": ["outer / 2", "height"]},
      {"kind": "line", "to": ["bore / 2", "height"]}
    ]
  }
}
```

[Spool: the whole recipe](features/revolve.json)

### Outline turned only partly

![Half ring](features/revolve_half.webp)

With an `angle` below 360 degrees you get a part of a ring.

```json
{
  "id": "body", "type": "revolve", "axis": "z", "angle": 180,
  "outline": {
    "start": ["inner / 2", 0],
    "segments": [
      {"kind": "line", "to": ["outer / 2", 0]},
      {"kind": "line", "to": ["outer / 2", "height"]},
      {"kind": "line", "to": ["inner / 2", "height"]}
    ]
  }
}
```

[Half ring: the whole recipe](features/revolve_half.json)

## Holes and recesses

They sit on a flat face, which is called by its name. Positions are counted from the middle of that
face.

### Hole

![Mounting plate](features/hole.webp)

A round hole, here for two M4 screws. Without a `depth` it goes all the way through.

```json
{
  "id": "holes", "type": "hole", "on": "body.top",
  "at": [["-hole_spacing / 2", 0], ["hole_spacing / 2", 0]], "diameter": "screw_hole",
  "for_screw": "M4"
}
```

[Mounting plate: the whole recipe](features/hole.json)

### Hole with a bottom

![Magnet holder](features/hole_blind.webp)

With a `depth` the hole ends inside the part. Use it for magnets and pins.

```json
{
  "id": "seat", "type": "hole", "on": "body.top", "diameter": "magnet",
  "depth": "seat_depth"
}
```

[Magnet holder: the whole recipe](features/hole_blind.json)

### Countersunk hole

![Plate for flat screws](features/hole_countersunk.webp)

A hole with a cone at the top. The head of a flat screw disappears in it.

```json
{
  "id": "holes", "type": "hole", "on": "body.top",
  "at": [["-hole_spacing / 2", 0], ["hole_spacing / 2", 0]], "diameter": "screw_hole",
  "style": "countersunk", "head_diameter": "screw_head", "for_screw": "M4"
}
```

[Plate for flat screws: the whole recipe](features/hole_countersunk.json)

### Counterbored hole

![Clamping block](features/hole_counterbored.webp)

A hole with a wider step at the top. A round or hexagonal screw head disappears in it.

```json
{
  "id": "holes", "type": "hole", "on": "body.top",
  "at": [["-hole_spacing / 2", 0], ["hole_spacing / 2", 0]], "diameter": "screw_hole",
  "style": "counterbored", "head_diameter": "screw_head", "head_depth": "head_depth",
  "for_screw": "M5"
}
```

[Clamping block: the whole recipe](features/hole_counterbored.json)

### Slot

![Adjustable plate](features/slot.webp)

A long hole with round ends. The part can be moved a little before the screw is tightened.

```json
{
  "id": "slot", "type": "slot", "on": "body.top", "length": "slot_length",
  "width": "slot_width"
}
```

[Adjustable plate: the whole recipe](features/slot.json)

### Pocket

![Tray](features/pocket.webp)

A rectangular recess. Use it for trays and for things that are set into the part.

```json
{
  "id": "inside", "type": "pocket", "on": "body.top", "size": ["inner_width", "inner_depth"],
  "depth": "pocket_depth", "corner_radius": "corner"
}
```

[Tray: the whole recipe](features/pocket.json)

## Posts and ribs

### Post

![Board base](features/boss.webp)

A raised round post, with or without a hole for a screw. Use it to hold a circuit board away from
the floor.

```json
{
  "id": "posts", "type": "boss", "on": "body.top",
  "at": [
    ["-width / 2 + 6", "-depth / 2 + 6"],
    ["width / 2 - 6", "-depth / 2 + 6"],
    ["-width / 2 + 6", "depth / 2 - 6"],
    ["width / 2 - 6", "depth / 2 - 6"]
  ],
  "diameter": "post", "height": "post_height", "hole_diameter": "post_hole"
}
```

[Board base: the whole recipe](features/boss.json)

### Rib

![Bracket with a rib](features/rib.webp)

A triangle in the corner between two faces. The part gets much stiffer with little material.

```json
{
  "id": "rib", "type": "rib", "between": ["body.inner_floor", "body.inner_wall"],
  "legs": ["rib_leg", "rib_leg"], "thickness": "rib_thickness"
}
```

[Bracket with a rib: the whole recipe](features/rib.json)

## Edges

A rounding that is too large is made as large as possible, and you are told.

### Fillet

![Rounded plate](features/fillet.webp)

Rounds edges, here the four corners of a plate.

```json
{
  "id": "corners", "type": "fillet",
  "edges": [{"kind": "along", "feature": "body", "axis": "z"}], "radius": "corner"
}
```

[Rounded plate: the whole recipe](features/fillet.json)

### Fillet in an inner corner

![Strong corner](features/fillet_inner.webp)

A part often breaks in a sharp inner corner first. A rounding there makes it stronger.

```json
{
  "id": "inner_corner", "type": "fillet",
  "edges": [{"kind": "between", "faces": ["body.inner_floor", "body.inner_wall"]}],
  "radius": "rounding"
}
```

[Strong corner: the whole recipe](features/fillet_inner.json)

### Chamfer

![Locating pin](features/chamfer.webp)

Cuts edges at 45 degrees. A pin finds its hole more easily.

```json
{
  "id": "tip", "type": "chamfer", "edges": [{"kind": "around", "face": "pin.top"}],
  "size": "bevel"
}
```

[Locating pin: the whole recipe](features/chamfer.json)

## Hollow parts

### Open box

![Open box](features/hollow_open.webp)

Takes out the inside and leaves walls. The faces in `open` are removed.

```json
{"id": "inside", "type": "hollow", "wall": "wall", "open": ["body.top"]}
```

[Open box: the whole recipe](features/hollow_open.json)

### Closed hollow part

![Float](features/hollow_closed.webp)

Without `open`, the part stays closed on all sides. The picture shows it cut open.

```json
{"id": "inside", "type": "hollow", "wall": "wall"}
```

[Float: the whole recipe](features/hollow_closed.json)

## Repeating

A change to the first one changes all of them. The count includes the first one.

### Row

![Ventilation grille](features/linear_pattern.webp)

Repeats earlier features in a row, here one slot for air.

```json
{
  "id": "slot", "type": "slot", "on": "body.top",
  "at": [["-(slots - 1) * slot_spacing / 2", 0]], "length": "depth - 14", "width": 4,
  "angle": 90
},
{
  "id": "row", "type": "linear_pattern", "of": ["slot"], "axis": "x", "count": "slots",
  "spacing": "slot_spacing"
}
```

[Ventilation grille: the whole recipe](features/linear_pattern.json)

### Grid

![Hole plate](features/linear_pattern_grid.webp)

With a second axis, the row becomes a grid.

```json
{
  "id": "holes", "type": "hole", "on": "body.top",
  "at": [["-(columns - 1) * hole_spacing / 2", "-(rows - 1) * hole_spacing / 2"]],
  "diameter": 6
},
{
  "id": "grid", "type": "linear_pattern", "of": ["holes"], "axis": "x", "count": "columns",
  "spacing": "hole_spacing", "second_axis": "y", "second_count": "rows",
  "second_spacing": "hole_spacing"
}
```

[Hole plate: the whole recipe](features/linear_pattern_grid.json)

### Circle

![Flange](features/circular_pattern.webp)

Repeats earlier features around an axis. Use it for the screw holes of a flange.

```json
{
  "id": "screw_holes", "type": "hole", "on": "body.top", "at": [["bolt_circle / 2", 0]],
  "diameter": 6.6, "for_screw": "M6"
},
{"id": "circle", "type": "circular_pattern", "of": ["screw_holes"], "count": "screws"}
```

[Flange: the whole recipe](features/circular_pattern.json)

### Mirror

![Block with two ears](features/mirror.webp)

Copies earlier features to the other side. Only the left ear and its hole are described here.

```json
{
  "id": "ear", "type": "block", "size": ["ear", "depth", 4],
  "at": ["-width / 2 - ear / 2", 0, 0]
},
{"id": "ear_hole", "type": "hole", "on": "ear.top", "diameter": 4.5, "for_screw": "M4"},
{"id": "both_sides", "type": "mirror", "of": ["ear", "ear_hole"], "plane": "yz"}
```

[Block with two ears: the whole recipe](features/mirror.json)
