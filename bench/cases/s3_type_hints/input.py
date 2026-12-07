"""Vector math utilities."""

import math


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def magnitude(v):
    return math.sqrt(dot(v, v))


def normalise(v):
    m = magnitude(v)
    if m == 0:
        raise ValueError("cannot normalise zero vector")
    return [x / m for x in v]


def cross_2d(a, b):
    return a[0] * b[1] - a[1] * b[0]


def lerp(a, b, t):
    return a + (b - a) * t


class Vec2:
    def __init__(self, x, y):
        self.x = x
        self.y = y

    def length(self):
        return math.sqrt(self.x ** 2 + self.y ** 2)

    def __add__(self, other):
        return Vec2(self.x + other.x, self.y + other.y)

    def __repr__(self):
        return f"Vec2({self.x}, {self.y})"
