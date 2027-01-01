# The part recipe

A recipe describes one solid part as data. The AI fills it in, our own code turns it into CadQuery
calls, and nothing in it is ever executed. The schema is in
[`src/part_whisper/recipe/schema.py`](../src/part_whisper/recipe/schema.py). This page holds the
rules that a schema can't express.

Every feature has a picture and a small example in [FEATURES.md](FEATURES.md).

## Units and directions

- Every length is in millimeters and every angle in degrees. Inches are converted when they are
  read. `display_unit` only changes what the user sees.
- **X** runs from left to right, **Y** from front to back, **Z** from bottom to top.
- "Left", "right", "front" and "back" are seen by someone who stands in front of the part. A part
  that is fixed to a wall has the wall at its back.

## Parameters and formulas

Every slider is a parameter with a plain number as its value. Sizes in features are numbers or
formulas that use parameters, such as `"width / 2 - wall"`. Parameter values are never formulas, so
endless references are impossible.

```text
formula  = term  { ("+" | "-") term }
term     = factor { ("*" | "/") factor }
factor   = ["-" | "+"] factor | number | name | call | "(" formula ")"
call     = ("min" | "max") "(" formula "," formula { "," formula } ")"
number   = digits [ "." digits ]
name     = lower-case letter, then lower-case letters, digits or "_"
```

| Limit | Value |
| --- | --- |
| Length of a formula | 200 characters |
| Nesting depth | 20 |
| Largest number, also as a result between steps | 1,000,000 |
| Values in one `min` or `max` | 2 to 8 |

Not allowed: powers, scientific notation such as `1e5`, comparisons, quotes, dots after names, and
every other function. Division by zero is an error with a clear message. The reader must not use
`eval`, `exec`, `compile` or `ast`.

`source` says where a value came from: `user` ("you said so"), `standard` or `assumed`. Values
marked `user` are locked. Only the user can change them, by slider or by saying so.

## Placement

- Blocks, cylinders and profiles have an outer box. `at` is the **centre of the bottom of that
  box**. The default `[0, 0, 0]` puts a part in the middle, standing on the ground.
- Outlines of `extrude` use the coordinates of their plane directly: `xy` is `[x, y]` pushed along
  Z, `xz` is `[x, z]` pushed along Y, `yz` is `[y, z]` pushed along X.
- Outlines of `revolve` are `[radius, position on the axis]`. A radius is never negative.
- Holes, slots, pockets and bosses sit on a named flat face. Their positions are `[u, v]` from the
  **centre of that face** as its own feature made it, before anything was cut away. U and V always
  point in the positive direction of the axes, no matter from which side the face is seen:

| Face looks toward | U | V |
| --- | --- | --- |
| left or right | Y | Z |
| front or back | X | Z |
| bottom or top | X | Y |

- `"through"` goes through the whole part. To cut one wall only, give a depth, for example
  `"wall + 1"`.
- The angle of a slot turns from U toward V.
- The `offset` of a rib runs along the positive axis of the corner line, from the middle of the
  shorter of the two faces.
- The two `legs` of a rib are its lengths along the first and the second face of `between`. A leg that
  is longer than the part below it would stick out. It is reduced to where the part ends, and the
  build says so, as with a rounding that is too large.

## Face names

Faces are always called `<feature id>.<face name>`, never by number.

| Feature | Face names |
| --- | --- |
| `block` | `left` `right` `front` `back` `bottom` `top` |
| `cylinder` | `side`, and the two ends by direction: `bottom` `top`, `left` `right` or `front` `back` |
| `profile` l | `back` `bottom` `left` `right` `top` (upper end of the wall) `front` (front end of the floor) `inner_floor` `inner_wall` |
| `profile` u | `bottom` `left` `right` `front` `back` `top_left` `top_right` `inner_floor` `inner_left` `inner_right` |
| `profile` t | `bottom` `left` `right` `front` `back` (ends of the floor) `top` `floor_front` `floor_back` `wall_front` `wall_back` |
| `extrude` | `start` `end`, and `edge_1`, `edge_2` and so on in drawing order. The closing line is the last one. |
| `revolve` | `edge_1`, `edge_2` and so on. Also `start` `end` when the angle is below 360. |
| `hole` | `wall` `bottom` `head` |
| `slot` | `wall` `bottom` |
| `pocket` | `wall` `bottom` |
| `boss` | `side` `top` `hole` |
| `rib` | `slope` `side_low` `side_high` |
| `fillet`, `chamfer` | `surface` |
| `hollow` | `inner_` plus the name of the outer face of the first feature, such as `inner_bottom` |

A name stands for every piece of its surface that is left in the finished part. When nothing is left
of a face that is needed, the build reports it in plain words.

When two features lie flush, their faces are one large face in the finished part, and both names stand
for all of it. Held and loaded faces are different: the strength check holds and loads only the area
that the named feature made itself, and the 3D view marks the same area. When this area is not clear,
the strength shows "could not check".

## Details

- `"through"` goes one way: from the face inward, through everything behind it.
- A name can stand for several faces, for example after a mirror. A feature on such a name is made on
  each of them. The centre of a face is the middle of its outer box.
- `head_depth` of a countersunk hole is the depth of the whole head. Without `hole_depth`, the hole of
  a boss is as deep as the boss is high.
- `around` skips smooth edges and edges between two pieces with the same name.
- A revolve below 360 degrees starts at the next axis (X for Z, Y for X, Z for Y) and turns
  right-handed.
- Sizes go from 0.01 to 2,000 mm.

## Measures

A `measure` says how to find a size on the finished part. It is used for the drawing and the table.

| `kind` | What is measured |
| --- | --- |
| `size` | Outer size along an axis |
| `distance` | Distance between two parallel flat faces |
| `diameter` | A hole, cylinder or post. `part` is `main`, `head` or `hole` (the hole in a post) |
| `radius` | A rounding, or the size of a bevel |
| `spacing` | Distance between two positions of one feature |
| `to_face` | Distance from a position to a flat face |
| `depth` | Depth of a pocket, slot or hole that does not go through |
| `extent` | Full length or width of a slot, or of a pocket (length along U) |
| `leg` | Length of a rib along the `first` or the `second` of its two faces (`along`) |
| `count` | How often a feature is found |

An angle can't be measured yet. A value without a clear measurement shows "could not check".

The size of something that the part must fit, such as a stick of 22 mm, is not a size of the part.
Give its parameter no `measure`, and add a requirement that measures the hole or the gap made from it,
with the name of the parameter as its goal: `"at_least": "stick"` (or `at_most` for a plug). The goal
then follows the slider. Only this row is shown, as long as the measured size is close to the goal
(within 1 mm or 5 %).

## Order and patterns

Features are built in the order of the list, and may only refer to earlier ones. The first feature
must be a body that adds material. Patterns and mirrors repeat earlier features, and their counts
include the original. A circular pattern of 360 degrees divides the circle by the count, a smaller
angle is divided by the count minus one. At most 200 copies are made, and copies in the same place
count once. Roundings are made again on every copy, and `hollow` can't be repeated. Measurements and face names of a repeated feature cover all copies.

## Requirements

`requirements` holds what the user asked for, with their own words in `said`. After every build the
finished solid is measured and compared with it. A parameter with the source `user` also becomes a
row in the table "What you asked for / what you got", using its `measure`. A requirement is never
reported as met because the recipe says so.

`special_use` marks parts whose strength is not rated, such as parts that hold people.
