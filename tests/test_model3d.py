"""3D models: one address holds all of it."""

import base64
import gzip
import json

import pytest

from freefall.brain import model3d, shapes
from freefall.brain.model3d import Thing


@pytest.mark.parametrize(
    "said, what",
    [
        ("Make a 3D model of a house", "a house"), ("make me a 3D castle", "a castle"), ("3D print a phone stand", "a phone stand"), ("make a chair in 3D", "a chair"),
        ("design a box 40 by 20 by 10 millimeters to 3D print", "a box 40 by 20 by 10 millimeters"), ("make a three d model of a tree", "a tree"), ("make a 3D model", ""),
        ("watch a 3d movie", None), ("make a house", None), ("what is a 3d printer", None),
    ],
)  # fmt: skip
def test_asked_for(said, what):
    assert model3d.asks(said) == what


def test_the_things():
    assert model3d.things("a red car and two trees") == ([Thing("car", "red"), Thing("tree"), Thing("tree")], [])
    assert model3d.things("a christmas tree, a snowman and a guitar") == ([Thing("christmas tree"), Thing("snowman")], ["guitar"])
    assert model3d.things("a box 40 by 20 by 10 millimeters")[0] == [Thing("box", "", (1.0, 0.5, 0.25))]
    assert model3d.things("a box 4 by 2 by 1 centimeters")[0] == [Thing("box", "", (1.0, 0.5, 0.25))]


def test_changing_it():
    scene = [Thing("house"), Thing("tree")]
    assert model3d.changed("make the house blue", scene)[0] == [Thing("house", "royalblue"), Thing("tree")]
    assert model3d.changed("make the tree twice as big", scene)[0][1].by == (2, 2, 2)
    assert model3d.changed("add a dog", scene)[0][2] == Thing("dog")
    assert model3d.changed("remove the tree", scene)[0] == [Thing("house")]
    assert model3d.changed("add an elephant", scene)[1] == ["elephant"]
    for said in ("open youtube", "make it full screen", "make the castle red", "scroll down"):
        assert model3d.changed(said, scene) is None, said
    assert model3d.turns("turn it around") == "around" and model3d.turns("turn it off") == "" and model3d.saves("download it")


def test_every_thing_is_whole():
    for name, parts in shapes.THINGS.items():
        for part in parts.split("|"):
            shape, _, *numbers = part.split()
            assert shape in shapes._SHAPES and len(numbers) == 6, (name, part)
            [float(n) for n in numbers]
        assert set(shapes._MORE.values()) <= set(shapes.THINGS) and set(shapes.USUAL) <= set(shapes.THINGS)


def test_the_address_holds_it():
    address = model3d.address([Thing("house", "red"), Thing("dog")], 3)
    assert address.startswith("https://openscad.ochafik.com/?3#")
    state = json.loads(gzip.decompress(base64.b64decode(address.split("#", 1)[1])))
    code = state["params"]["sources"][0]["content"]
    assert "module roof_" in code and code.count("\ntranslate") == 2 and code.count("{") == code.count("}")
