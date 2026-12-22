"""Validation and canonical representations shared by import, sync and lookup."""
from dataclasses import dataclass
from datetime import datetime
import re


@dataclass(frozen=True)
class Game:
    label: str
    count: int
    maximum: int
    extra_column: str | None = None


GAMES = {
    "lotto649": Game("大樂透", 6, 49, "special_num"),
    "super_lotto": Game("威力彩", 6, 38, "second_zone"),
    "daily_cash": Game("今彩539", 5, 39),
}


def game_spec(game: str) -> Game:
    if game not in GAMES:
        raise ValueError("未知的彩券類型。")
    return GAMES[game]


def integer(value) -> int:
    if type(value) is int:
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9]+", value.strip()):
        return int(value.strip())
    raise ValueError("號碼及期別必須為整數。")


def normalize_period(value) -> str:
    n = integer(value)
    if n <= 0:
        raise ValueError("期別必須是正整數。")
    return str(n)


def normalize_date(value) -> str:
    raw = str(value).strip().split("T", 1)[0].split(" ", 1)[0].replace("/", "-")
    return datetime.strptime(raw, "%Y-%m-%d").date().isoformat()


def validate_main(game, numbers) -> tuple[int, ...]:
    spec = game_spec(game)
    nums = tuple(sorted(integer(n) for n in numbers))
    if len(nums) != spec.count or len(set(nums)) != spec.count:
        raise ValueError(f"{spec.label}需要 {spec.count} 個不重複的號碼。")
    if any(not 1 <= n <= spec.maximum for n in nums):
        raise ValueError(f"{spec.label}號碼範圍是 1～{spec.maximum}。")
    return nums


def validate_ticket(game, numbers, extra=None):
    main = validate_main(game, numbers)
    if game == "super_lotto":
        extra = integer(extra)
        if not 1 <= extra <= 8:
            raise ValueError("威力彩第二區號碼範圍是 1～8。")
    elif extra is not None:
        raise ValueError("此查詢不接受額外號碼。")
    return main, extra


def parse_ticket(game: str, text: str):
    if not isinstance(text, str) or not re.fullmatch(
        r"\s*[0-9]+(?:[\s,，]+[0-9]+)*\s*", text
    ):
        raise ValueError("請只輸入數字，以空白或逗號分隔。")
    nums = [int(n) for n in re.findall(r"[0-9]+", text)]
    if game == "super_lotto":
        if len(nums) != 7:
            raise ValueError("威力彩需要 6 個第一區號碼與 1 個第二區號碼。")
        return validate_ticket(game, nums[:6], nums[-1])
    return validate_ticket(game, nums)


@dataclass(frozen=True)
class Draw:
    game: str
    draw_id: str
    date: str
    numbers: tuple[int, ...]
    extra: int | None = None

    @classmethod
    def create(cls, game, draw_id, date, numbers, extra=None):
        spec = game_spec(game)
        main = validate_main(game, numbers)
        if spec.extra_column:
            extra = integer(extra)
            maximum = 8 if game == "super_lotto" else spec.maximum
            if not 1 <= extra <= maximum:
                raise ValueError("額外號碼超出範圍。")
            if game == "lotto649" and extra in main:
                raise ValueError("大樂透特別號不可與主號重複。")
        elif extra is not None:
            raise ValueError("此彩券沒有額外號碼。")
        return cls(game, normalize_period(draw_id), normalize_date(date), main, extra)

    @property
    def sort_key(self):
        return self.date, int(self.draw_id)

    @property
    def combination(self):
        return (self.numbers, self.extra) if self.game == "super_lotto" else self.numbers
