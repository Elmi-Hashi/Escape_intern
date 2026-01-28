from ..rooms import ROOMS_VIEW
from ..items import ITEMS
from ..clues import CLUES_VIEW, CLUES_TRUTH
from ..puzzles import PUZZLES_VIEW, PUZZLES_TRUTH
from ..exit import EXITS

GAME_VIEW = {
  "rooms": ROOMS_VIEW,
  "items": list(ITEMS.keys()),
  "clues": CLUES_VIEW,
  "puzzles": PUZZLES_VIEW,
  "exits": EXITS,
}

TRUTH = {
  "items": ITEMS,
  "clues": CLUES_TRUTH,
  "puzzles": PUZZLES_TRUTH,
  "exits": EXITS,
}
