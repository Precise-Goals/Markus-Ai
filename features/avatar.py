"""The talking avatar: a live Live2D character."""

from typing import NamedTuple

TERMS = ("The avatars belong to Live2D Inc. and come straight from its public samples. By downloading one, "
         "you accept Live2D's terms: https://www.live2d.com/eula/live2d-sample-model-terms_en.html")
NOTICE = ("This content uses sample data owned and copyrighted by Live2D Inc. The sample data are "
          "utilized in accordance with terms and conditions set by Live2D Inc. This content itself "
          "is created at the author's sole discretion.")


class Avatar(NamedTuple):
    title: str
    gender: str


# Only these four: Live2D's licence does not allow a program that loads any avatar.
AVATARS = {
    "haru": Avatar("Haru", "female"),
    "mao": Avatar("Mao", "female"),
    "ren": Avatar("Ren", "male"),
    "wanko": Avatar("Wanko", "neutral"),
}
