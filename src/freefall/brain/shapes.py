"""Things for a 3D scene, each made of a few parts that stand where they
should: `shape color x y z width depth height`, in millimetres. x goes to the
right, y to the back, z up; x and y are the middle of the part, z its bottom.
A color of "-" is the one the user asks for (or the usual one, in `USUAL`)."""

from __future__ import annotations

THINGS: dict[str, str] = {
    "box": "box - 0 0 0 40 40 40",
    "ball": "ball - 0 0 0 40 40 40",
    "cylinder": "tube - 0 0 0 30 30 45",
    "cone": "cone - 0 0 0 40 40 50",
    "pyramid": "pyramid - 0 0 0 50 50 40",
    "ring": "ring - 0 0 0 50 50 12",
    "star": "star - 0 0 0 60 60 10",
    "heart": "heart - 0 0 0 50 50 12",
    "dice": "round - 0 0 0 40 40 40|ball black 0 0 38 7 7 4|ball black -10 -20 10 7 4 7|ball black 10 -20 24 7 4 7|ball black 20 0 17 4 7 7|ball black 20 -10 7 4 7 7|ball black 20 10 27 4 7 7",
    "cup": "cup - 0 0 0 36 36 45|handle - 21 0 9 26 6 26",
    "bowl": "bowl - 0 0 0 60 60 28",
    "vase": "vase - 0 0 0 36 36 70",
    "plate": "tube - 0 0 0 40 40 2|cone2 - 0 0 2 40 60 5",
    "bottle": "tube - 0 0 0 24 24 50|cone2 - 0 0 50 24 10 10|tube - 0 0 60 10 10 10|tube white 0 0 70 12 12 5",
    "table": "box - 0 0 40 80 50 4|box - -36 -21 0 5 5 40|box - 36 -21 0 5 5 40|box - -36 21 0 5 5 40|box - 36 21 0 5 5 40",
    "chair": "box - 0 0 24 30 30 4|box - -12.5 -12.5 0 4 4 24|box - 12.5 -12.5 0 4 4 24|box - -12.5 12.5 0 4 4 24|box - 12.5 12.5 0 4 4 24|box - -12.5 13 28 4 4 32|box - 12.5 13 28 4 4 32|box - 0 13 46 24 3 14",
    "sofa": "round - 0 0 5 80 36 14|round - 0 14 5 80 12 36|round - -37 0 5 12 36 24|round - 37 0 5 12 36 24|round white -16 -4 18 30 26 6|round white 16 -4 18 30 26 6|tube black -34 -14 0 4 4 6|tube black 34 -14 0 4 4 6|tube black -34 14 0 4 4 6|tube black 34 14 0 4 4 6",
    "bed": "box sienna 0 0 6 50 80 8|round white 0 0 13 48 76 10|round - 0 -12 15 50 54 10|round white -12 28 21 20 14 6|round white 12 28 21 20 14 6|box sienna 0 41 0 52 4 34|box sienna 0 -41 0 52 4 18|box sienna -23 -38 0 4 4 6|box sienna 23 -38 0 4 4 6",
    "shelf": "box - -28 0 0 4 20 80|box - 28 0 0 4 20 80|box - 0 0 2 56 20 3|box - 0 0 26 56 20 3|box - 0 0 50 56 20 3|box - 0 0 77 60 20 3|box - 0 9 0 56 2 80",
    "lamp": "tube dimgray 0 0 0 26 26 4|tube dimgray 0 0 4 4 4 44|cone2 - 0 0 44 44 26 26",
    "house": "box - 0 0 0 50 40 30|roof firebrick 0 0 30 58 48 22|box sienna 0 -20 0 10 2 18|box lightblue -16 -20 12 9 2 9|box lightblue 16 -20 12 9 2 9|box lightblue 25 0 12 2 9 9|box gray 14 8 36 7 7 20",
    "castle": "box - 0 0 0 60 60 26|tube - -30 -30 0 18 18 42|tube - 30 -30 0 18 18 42|tube - -30 30 0 18 18 42|tube - 30 30 0 18 18 42|cone navy -30 -30 42 22 22 18|cone navy 30 -30 42 22 22 18|cone navy -30 30 42 22 22 18|cone navy 30 30 42 22 22 18|box sienna 0 -30 0 14 2 18|box - -16 -28 26 6 4 6|box - -5 -28 26 6 4 6|box - 6 -28 26 6 4 6|box - 17 -28 26 6 4 6|box - 0 4 26 24 24 30|pyramid navy 0 4 56 28 28 18",
    "tower": "tube - 0 0 0 30 30 70|tube - 0 0 70 38 38 8|cone firebrick 0 0 78 42 42 28|box sienna 0 -15 0 10 3 16|box lightblue 0 -15 34 6 3 9|box lightblue 0 -15 54 6 3 9",
    "tree": "tube sienna 0 0 0 9 9 24|ball - 0 0 18 40 40 38|ball - -12 4 20 26 26 24|ball - 13 -4 24 26 26 24",
    "christmas tree": "tube sienna 0 0 0 9 9 14|cone - 0 0 12 52 52 28|cone - 0 0 28 42 42 24|cone - 0 0 44 30 30 22|ball red -14 -13 20 6 6 6|ball red 12 -12 32 6 6 6|ball gold 0 -13 42 6 6 6|ball gold 0 0 64 9 9 9",
    "flower": "tube green 0 0 0 4 4 44|ball green 8 0 12 16 6 5|ball green -8 0 20 16 6 5|ball gold 0 0 41 14 14 10|ball - 14 0 42 16 14 6|ball - -14 0 42 16 14 6|ball - 7 12 42 14 16 6|ball - -7 12 42 14 16 6|ball - 7 -12 42 14 16 6|ball - -7 -12 42 14 16 6",
    "mushroom": "tube white 0 0 0 14 14 26|dome - 0 0 22 46 46 24|ball white 0 -14 38 9 7 6|ball white 14 2 38 8 8 6|ball white -13 4 38 8 8 6",
    "car": "round - 0 0 8 80 36 14|round lightblue -4 0 20 44 32 14|round - -4 0 31 40 30 4|wheel black -24 -17 0 18 6 18|wheel black 24 -17 0 18 6 18|wheel black -24 17 0 18 6 18|wheel black 24 17 0 18 6 18|ball yellow 40 -11 12 4 7 6|ball yellow 40 11 12 4 7 6",
    "truck": "box - -14 0 10 60 34 34|round red 28 0 8 26 34 26|box lightblue 39 0 20 5 28 11|box dimgray 0 0 7 84 24 5|wheel black -32 -16 0 16 6 16|wheel black 26 -16 0 16 6 16|wheel black -32 16 0 16 6 16|wheel black 26 16 0 16 6 16",
    "train": "box - -12 0 10 36 28 30|box black -12 0 40 42 34 4|lying - 22 0 11 40 24 24|tube black 32 0 32 8 8 14|cone2 black 32 0 46 8 13 6|wheel dimgray -22 -14 0 16 5 16|wheel dimgray -2 -14 0 16 5 16|wheel dimgray 18 -14 0 16 5 16|wheel dimgray 34 -14 0 12 5 12|wheel dimgray -22 14 0 16 5 16|wheel dimgray -2 14 0 16 5 16|wheel dimgray 18 14 0 16 5 16|wheel dimgray 34 14 0 12 5 12|box lightblue -12 -14 24 16 2 10",
    "boat": "hull - 0 0 0 80 30 16|tube sienna 4 0 14 3 3 56|sail white 4 0 22 34 2 44|flag red 4 0 66 14 1 8",
    "ship": "hull - 0 0 0 110 34 18|box white -4 0 18 62 24 12|box white -8 0 30 42 20 10|tube red -18 0 40 10 10 18|tube red 2 0 40 10 10 18|tube black -18 0 58 10 10 4|tube black 2 0 58 10 10 4",
    "plane": "lying - 0 0 10 90 14 14|ball - 44 0 10 24 14 14|round - 4 0 14 20 100 3|round - -40 0 18 12 36 3|round red -40 0 22 14 3 22|lying gray 10 -28 6 16 7 7|lying gray 10 28 6 16 7 7|ball lightblue 46 0 18 10 9 6",
    "helicopter": "ball - 8 0 10 46 28 28|lying - -30 0 22 44 6 6|round red -50 0 20 8 3 18|tube dimgray 8 0 36 4 4 8|box black 8 0 44 100 5 2|box black 8 0 44 5 100 2|ball lightblue 20 0 16 24 22 20|lying dimgray 8 -12 0 50 4 4|lying dimgray 8 12 0 50 4 4|box dimgray -2 -12 3 3 3 10|box dimgray 18 -12 3 3 3 10|box dimgray -2 12 3 3 3 10|box dimgray 18 12 3 3 3 10",
    "rocket": "tube - 0 0 12 24 24 56|cone red 0 0 68 24 24 26|cone2 dimgray 0 0 4 18 12 8|ball lightblue 0 -11 48 10 4 10|round red -16 0 4 12 3 24|round red 16 0 4 12 3 24|round red 0 16 4 3 12 24|round red 0 -16 4 3 12 24|cone2 orange 0 0 0 4 14 5",
    "robot": "round - 0 0 24 32 22 32|round - 0 0 60 24 20 20|tube dimgray 0 0 55 8 8 6|ball yellow -6 -10 68 6 4 6|ball yellow 6 -10 68 6 4 6|box black 0 -10 63 12 2 2|round dimgray -21 0 28 7 8 28|round dimgray 21 0 28 7 8 28|round dimgray -8 0 0 9 12 26|round dimgray 8 0 0 9 12 26|tube dimgray 0 0 80 2 2 8|ball red 0 0 87 5 5 5|box lightblue 0 -11 36 16 2 10",
    "person": "ball - 0 0 66 18 18 20|round blue 0 0 34 24 14 30|round navy -6 0 0 9 11 36|round navy 6 0 0 9 11 36|round blue -16 0 38 7 9 26|round blue 16 0 38 7 9 26|ball - -16 0 32 7 7 8|ball - 16 0 32 7 7 8|dome sienna 0 1 77 19 19 10|ball black -4 -8 75 3 2 3|ball black 4 -8 75 3 2 3|round black -6 -3 0 9 16 5|round black 6 -3 0 9 16 5",
    "snowman": "ball white 0 0 0 44 44 40|ball white 0 0 32 32 32 30|ball white 0 0 56 22 22 21|cone orange 0 0 0 0 0 0|ball black -4 -10 69 3 3 3|ball black 4 -10 69 3 3 3|nose orange 0 -10 65 4 12 4|tube black 0 0 75 26 26 2|tube black 0 0 77 16 16 13|ball black 0 -15 50 3 3 3|ball black 0 -16 43 3 3 3|round red 0 0 56 22 22 4",
    "dog": "round - 0 0 20 46 20 20|round - 28 0 34 22 18 18|ball - 39 0 35 16 12 11|ball black 46 0 40 4 5 4|round sienna 24 -9 36 7 4 16|round sienna 24 9 36 7 4 16|ball black 38 -5 45 3 3 3|ball black 38 5 45 3 3 3|round - -17 -6 0 7 7 24|round - -17 6 0 7 7 24|round - 17 -6 0 7 7 24|round - 17 6 0 7 7 24|round - -25 0 34 5 5 18",
    "cat": "round - 0 0 16 42 18 18|ball - 26 0 28 20 20 19|cone - 26 -6 43 7 7 10|cone - 26 6 43 7 7 10|ball green 35 -4 38 3 4 4|ball green 35 4 38 3 4 4|ball pink 36 0 34 3 3 3|round - -15 -5 0 6 6 20|round - -15 5 0 6 6 20|round - 15 -5 0 6 6 20|round - 15 5 0 6 6 20|round - -22 0 28 5 5 30",
    "bird": "ball - 0 0 14 34 22 22|ball - 15 0 28 17 16 16|nose2 orange 26 0 33 10 5 5|ball black 20 -6 37 3 3 3|ball black 20 6 37 3 3 3|ball - -2 -11 18 22 5 13|ball - -2 11 18 22 5 13|round - -20 0 22 16 10 4|tube orange 0 -4 0 2 2 16|tube orange 0 4 0 2 2 16|round orange 3 -4 0 9 5 2|round orange 3 4 0 9 5 2",
    "fish": "ball - 0 0 10 60 18 34|fin - -34 0 27 18 4 30|ball white 18 -7 28 8 5 8|ball white 18 7 28 8 5 8|ball black 20 -9 30 4 3 4|ball black 20 9 30 4 3 4|round - 0 0 40 20 3 10|round - 0 0 5 14 3 10",
    "stairs": "box - -25 0 0 10 34 8|box - -15 0 0 10 34 16|box - -5 0 0 10 34 24|box - 5 0 0 10 34 32|box - 15 0 0 10 34 40|box - 25 0 0 10 34 48",
    "bridge": "box - 0 0 30 130 26 4|box - -36 0 0 8 26 60|box - 36 0 0 8 26 60|box firebrick 0 -12 34 130 2 5|box firebrick 0 12 34 130 2 5|box - 0 -11 57 80 3 3|box - 0 11 57 80 3 3",
    "sword": "blade - 0 0 24 10 3 76|round gold 0 0 20 30 6 5|tube sienna 0 0 4 5 5 17|ball gold 0 0 0 8 8 8",
    "phone stand": "round - 0 0 0 60 60 6|lean - 0 14 4 60 6 60|round - 0 -24 4 60 6 12",
    "pencil holder": "cup - 0 0 0 60 60 80",
    "planet": "ball - 0 0 0 50 50 50|ring gold 0 0 22 96 96 4",
    "cake": "tube - 0 0 0 60 60 20|tube white 0 0 20 62 62 4|tube - 0 0 24 40 40 16|tube white 0 0 40 42 42 4|tube red 0 0 44 3 3 12|ball orange 0 0 56 4 4 7|tube red -10 4 44 3 3 12|ball orange -10 4 56 4 4 7|tube red 10 4 44 3 3 12|ball orange 10 4 56 4 4 7",
    "ice cream": "cone2 tan 0 0 0 2 26 44|ball - 0 0 38 30 30 28|ball pink 0 0 56 24 24 22|ball red 0 0 76 7 7 7",
    "hat": "tube - 0 0 0 60 60 3|tube - 0 0 3 34 34 30|tube red 0 0 4 35 35 6",
    "crown": "ring - 0 0 0 46 46 20|cone - 21 0 18 8 8 16|cone - -21 0 18 8 8 16|cone - 0 21 18 8 8 16|cone - 0 -21 18 8 8 16|cone - 15 15 18 8 8 16|cone - -15 15 18 8 8 16|cone - 15 -15 18 8 8 16|cone - -15 -15 18 8 8 16|ball red 0 -23 6 7 5 7",
}  # fmt: skip
USUAL = {
    "table": "sienna", "chair": "sienna", "shelf": "sienna", "sofa": "steelblue", "bed": "steelblue", "house": "tan", "castle": "lightgray", "tower": "lightgray", "tree": "forestgreen",
    "christmas tree": "darkgreen", "flower": "hotpink", "mushroom": "red", "car": "red", "truck": "white", "train": "darkgreen", "boat": "sienna", "ship": "navy", "plane": "white", "helicopter": "red",
    "rocket": "white", "robot": "silver", "person": "peachpuff", "snowman": "white", "dog": "tan", "cat": "orange", "bird": "deepskyblue", "fish": "orange", "stairs": "gray", "bridge": "lightgray",
    "sword": "silver", "dice": "white", "cup": "white", "plate": "white", "vase": "steelblue", "lamp": "beige", "heart": "red", "star": "gold", "ring": "gold", "planet": "orange", "cake": "pink",
    "ice cream": "beige", "hat": "black", "crown": "gold", "bottle": "green",
}  # fmt: skip
_MORE = {
    "cube": "box", "sphere": "ball", "tube": "cylinder", "donut": "ring", "doughnut": "ring", "torus": "ring", "die": "dice", "mug": "cup", "glass": "cup", "coffee cup": "cup", "coffee mug": "cup", "teacup": "cup", "dish": "plate",
    "couch": "sofa", "desk": "table", "bookshelf": "shelf", "bookcase": "shelf", "seat": "chair", "stool": "chair", "home": "house", "hut": "house", "cabin": "house", "building": "house", "fort": "castle", "lighthouse": "tower",
    "pine tree": "christmas tree", "xmas tree": "christmas tree", "rose": "flower", "toadstool": "mushroom", "race car": "car", "truck": "truck", "lorry": "truck", "locomotive": "train", "steam train": "train", "sailboat": "boat",
    "sailing boat": "boat", "cruise ship": "ship", "airplane": "plane", "aeroplane": "plane", "jet": "plane", "airplane model": "plane", "chopper": "helicopter", "spaceship": "rocket", "space ship": "rocket", "rocket ship": "rocket", "space rocket": "rocket",
    "man": "person", "woman": "person", "boy": "person", "girl": "person", "human": "person", "guy": "person", "snow man": "snowman", "puppy": "dog", "kitten": "cat", "kitty": "cat", "duck": "bird", "goldfish": "fish", "staircase": "stairs",
    "steps": "stairs", "phone holder": "phone stand", "stand for my phone": "phone stand", "pen holder": "pencil holder", "pencil cup": "pencil holder", "saturn": "planet", "birthday cake": "cake", "ice cream cone": "ice cream", "top hat": "hat",
    "square": "box", "circle": "ball", "block": "box", "brick": "box", "pot": "vase", "flower pot": "vase", "water bottle": "bottle",
}  # fmt: skip


def named(name: str) -> str:
    """The thing meant by a word, "" when there is none like it here."""
    name = " ".join(name.lower().split())
    for n in (name, name.removesuffix("s"), name.removesuffix("es")):
        if n in THINGS:
            return n
        if n in _MORE:
            return _MORE[n]
    return ""


_SHAPES = {
    "box": "translate([-W/2,-D/2,0])cube([W,D,H]);",
    "round": "hull()for(i=[-1,1],j=[-1,1],k=[0,1])translate([i*(W/2-R),j*(D/2-R),R+k*(H-2*R)])sphere(R,$fn=16);",
    "ball": "translate([0,0,H/2])scale([W,D,H]/2)sphere(1);",
    "tube": "scale([W,D,H])cylinder(d=1,h=1);",
    "cone": "scale([W,D,H])cylinder(d1=1,d2=0,h=1);",
    "cone2": "cylinder(d1=W,d2=D,h=H);",
    "dome": "scale([W/2,D/2,H])intersection(){sphere(1);translate([-1,-1,0])cube(2);}",
    "pyramid": "scale([W,D,H])rotate(45)cylinder(d1=sqrt(2),d2=0,h=1,$fn=4);",
    "roof": "translate([0,D/2,0])rotate([90,0,0])linear_extrude(D)polygon([[-W/2,0],[W/2,0],[0,H]]);",
    "ring": "difference(){cylinder(d=W,h=H);translate([0,0,-1])cylinder(d=W*.8,h=H+2);}",
    "star": "linear_extrude(H)polygon([for(i=[0:9])let(r=i%2?W*.2:W/2)[r*sin(i*36),r*cos(i*36)]]);",
    "heart": "linear_extrude(H)scale(W/50)rotate(45)translate([-12,-12]){square(26);translate([13,26])circle(13);translate([26,13])circle(13);}",
    "cup": "difference(){cylinder(d=W,h=H);translate([0,0,3])cylinder(d=W-6,h=H);}",
    "handle": "translate([0,0,H/2])rotate([90,0,0])difference(){cylinder(d=H,h=D,center=true);cylinder(d=H-2*D*.9,h=D+1,center=true);translate([-H-W*.12,0,0])cube(H*2,center=true);}",
    "bowl": "difference(){scale([W/2,D/2,H])intersection(){translate([0,0,1])sphere(1);translate([-1,-1,0])cube([2,2,1]);}translate([0,0,3])scale([W/2-3,D/2-3,H])intersection(){translate([0,0,1])sphere(1);translate([-1,-1,0])cube([2,2,1.1]);}}",
    "vase": "rotate_extrude()polygon(concat([[0,0]],[for(i=[0:20])[W/2*(.62+.38*sin(i*16.5-20)),i*H/20]],[for(i=[20:-1:1])[W/2*(.62+.38*sin(i*16.5-20))-3,i*H/20]],[[0,3]]));",
    "wheel": "translate([0,0,H/2])rotate([90,0,0]){cylinder(d=H,h=D,center=true);color(\"silver\")cylinder(d=H/2,h=D+1,center=true);}",
    "lying": "translate([0,0,H/2])rotate([0,90,0])cylinder(d=H,h=W,center=true);",
    "hull": "hull(){translate([-W/2,-D/2,H-1])cube([W*.7,D,1]);translate([W/2-1,-.5,H-1])cube([1,1,1]);translate([-W*.42,-D/4,0])cube([W*.62,D/2,1]);}",
    "sail": "rotate([90,0,0])linear_extrude(D,center=true)polygon([[1,0],[-W,0],[1,H]]);",
    "flag": "translate([0,-.5,0])cube([W,D,H]);",
    "nose": "translate([0,0,H/2])rotate([90,0,0])cylinder(d1=H,d2=0,h=D);",
    "nose2": "translate([-W/2,0,H/2])rotate([0,90,0])cylinder(d1=H,d2=0,h=W);",
    "fin": "rotate([90,0,0])linear_extrude(D,center=true)polygon([[-W/2,-H/2],[W/2,0],[-W/2,H/2]]);",
    "blade": "hull(){translate([-W/2,-D/2,0])cube([W,D,H*.88]);translate([-.5,-.5,H-1])cube([1,1,1]);}",
    "lean": "rotate([-18,0,0])translate([-W/2,-D/2,0])cube([W,D,H]);",
}  # fmt: skip


def scad(parts: list[str], usual: str) -> str:
    """OpenSCAD's code for the parts of one thing."""
    out = []
    for part in parts:
        shape, color, *size = part.split()
        x, y, z, w, d, h = (float(v) for v in size)
        if min(w, d, h) <= 0:
            continue
        r = f",R={min(w, d, h) / 4:g}" if shape == "round" else ""
        out.append(f'color("{usual if color == "-" else color}")translate([{x:g},{y:g},{z:g}]){shape}_({w:g},{d:g},{h:g}{r});')
    return "".join(out)


def modules(code: str) -> str:
    """The shapes `code` uses."""
    used = [name for name in _SHAPES if f"){name}_(" in code]
    return "$fn=40;" + "".join(f"module {name}_(W,D,H,R=2){{{_SHAPES[name]}}}" for name in used)
