"""
Pydantic models for Forge game entities.

Rooms and players live in memory for the duration of an active game.
Question objects validate structured AI output before it enters the game loop.
"""

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class GameStatus(str, Enum):
    """Lifecycle states a room can be in."""

    WAITING = "waiting"
    STARTING = "starting"
    ACTIVE = "active"
    FINISHED = "finished"


class GameMode(str, Enum):
    """Difficulty presets that set the question countdown duration."""

    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class PlayMode(str, Enum):
    """Competition formats supported by a room."""

    SOLO = "solo"
    CLASSIC = "classic"
    TEAM = "team"
    DUEL = "duel"


class RoundPhase(str, Enum):
    """Presentation state for the active round."""

    LOBBY = "lobby"
    QUESTION = "question"
    ANSWER_REVEAL = "answer_reveal"
    INTERMISSION_LEADERBOARD = "intermission_leaderboard"
    COMPLETE = "complete"


TIME_LIMIT_MS_BY_MODE = {
    GameMode.EASY: 30000,
    GameMode.MEDIUM: 20000,
    GameMode.HARD: 10000,
}

DEFAULT_GAME_MODE = GameMode.MEDIUM
DEFAULT_PLAY_MODE = PlayMode.CLASSIC


def time_limit_for_mode(mode: str | GameMode) -> int:
    """Return the round timer for the selected difficulty."""

    try:
        value = mode.value if isinstance(mode, GameMode) else str(mode).lower()
        return TIME_LIMIT_MS_BY_MODE[GameMode(value)]
    except (TypeError, ValueError):
        return TIME_LIMIT_MS_BY_MODE[DEFAULT_GAME_MODE]


class Question(BaseModel):
    """A single validated quiz question."""

    question: str = Field(..., description="The question text")
    options: list[str] = Field(..., min_length=4, max_length=4)
    correct_index: int = Field(..., ge=0, le=3)
    source: str = ""  # who wrote it: "bank" or a model name; never sent to players


class Player(BaseModel):
    """Represents one connected player in a room."""

    name: str
    user_id: Optional[str] = None
    score: int = 0
    correct_answers: int = 0
    streak: int = 0          # consecutive correct answers; resets on wrong/timeout
    answered: bool = False
    last_answer: Optional[int] = None
    websocket: Optional[object] = Field(default=None, exclude=True)
    proto: int = 1           # app generation; see HOST_TRANSFER_PROTO in websocket.py
    dropped_at: float = 0.0  # when their connection last ended
    left: bool = False       # it ended because they chose to leave

    model_config = {"arbitrary_types_allowed": True}


class Room(BaseModel):
    """The full in-memory state of one game room."""

    code: str
    host: str
    status: GameStatus = GameStatus.WAITING
    play_mode: PlayMode = DEFAULT_PLAY_MODE
    mode: GameMode = DEFAULT_GAME_MODE
    time_limit_ms: int = TIME_LIMIT_MS_BY_MODE[DEFAULT_GAME_MODE]
    phase: RoundPhase = RoundPhase.LOBBY
    players: dict[str, Player] = Field(default_factory=dict)
    questions: list[Question] = Field(default_factory=list)
    # The ai.LiveQuiz still filling `questions`, when AI writes them.
    quiz: Optional[object] = Field(default=None, exclude=True)
    current_q_index: int = 0
    # None: their clock ran out
    answers_this_round: dict[str, Optional[int]] = Field(default_factory=dict)
    points_gained: dict[str, int] = Field(default_factory=dict)
    # (player, question index) pairs already reported as wrong this game.
    reported: set[tuple[str, int]] = Field(default_factory=set)
    locked: bool = False  # If True, no more players can join
    entry_fees: dict[str, float] = Field(default_factory=dict)
    generation_ticket_user_id: Optional[str] = None
    generation_source: Optional[str] = None  # "free" or "ticket" — for correct refund on failure
    economy_finalized: bool = False
    # Wall-clock time (time.time()) the current question was broadcast.
    # Used to compute remaining time for a player who reconnects mid-question
    # after a dropped WebSocket (e.g. Cloud Run connection timeout).
    question_started_at: float = 0.0
    # Final GAME_OVER message, kept so a player who was offline when the game
    # ended still gets their result on reconnect.
    game_over_payload: dict = Field(default_factory=dict)

    # ── Coming and going ───────────────────────────────────────────────────────
    emptied_at: float = 0.0  # when the last connected player went away
    # Players removed from the lobby after a dropped connection: { name → user_id }.
    timed_out: dict[str, Optional[str]] = Field(default_factory=dict)
    timed_out_host: str = ""  # gets the host role back on return
    # The group that finished the previous game in this room: { name → user_id }.
    last_players: dict[str, Optional[str]] = Field(default_factory=dict)
    last_teams: dict[str, str] = Field(default_factory=dict)
    # Results owed to players who were offline when the game ended.
    missed_results: dict[str, dict] = Field(default_factory=dict)

    # ── Daily challenge fields ─────────────────────────────────────────────────
    daily: bool = False   # a Solo room that plays today's shared questions
    daily_day: str = ""   # the day it is being played for, once started

    # ── Team mode fields ───────────────────────────────────────────────────────
    # teams: { player_name → team_id }  where team_id is "A" or "B"
    teams: dict[str, str] = Field(default_factory=dict)
    # team_names: { "A" → "Red Dragons", "B" → "Blue Phoenix" }
    team_names: dict[str, str] = Field(
        default_factory=lambda: {"A": "Team A", "B": "Team B"}
    )
    # team_topics: { "A" → "Movies", "B" → "Cricket" }
    # Host triggers a random pick; the winner becomes room.topic
    # Both keys always exist: released apps crash in the lobby without them.
    team_topics: dict[str, str] = Field(default_factory=lambda: {"A": "", "B": ""})
    # The resolved topic after randomisation (also used by classic/solo)
    topic: str = ""

    # ── Duel mode fields (Sync 1v1 Duel Queue) ─────────────────────────────────
    duel_is_bot: bool = False            # practice match vs bot — no fees/trophies
    duel_bot_name: str = ""              # display name of the bot player, if any
    duel_bot_accuracy: float = 0.6       # per-match bot correctness probability
    # The saved_duels.SavedRival being played against. It takes the bot's place,
    # so duel_is_bot is set too: no fees, no trophies, one person in the room.
    duel_saved: Optional[object] = Field(default=None, exclude=True)
    duel_deck: str = ""  # names this set of questions, see supabase/12_saved_duels.sql
    # What each person did, per question: { name → [(option, ms, points)] }.
    duel_log: dict[str, list[tuple]] = Field(default_factory=dict)
    answer_ms: dict[str, int] = Field(default_factory=dict)  # this question
    # Reserve bank questions consumed one at a time by sudden-death tiebreakers.
    duel_reserves: list[Question] = Field(default_factory=list)
    sudden_death_count: int = 0
    # Set when a player abandons an ACTIVE duel — the named player wins by forfeit.
    duel_forfeit_winner: str = ""
    # Topic-pick phase state: the 3 offered topics and each player's pick.
    duel_topic_options: list[str] = Field(default_factory=list)
    duel_picks: dict[str, str] = Field(default_factory=dict)
    duel_vs_shown: bool = False  # the VS screen pause has been started
    duel_waits: int = 0          # how often someone started waiting for an absent rival
    # Rematch handshake: names of players who have requested a rematch.
    duel_rematch_votes: set[str] = Field(default_factory=set)

    # ── Power-up state ─────────────────────────────────────────────────────────
    # "player:powerup_id" pairs used THIS question (reset each broadcast) —
    # blocks double-firing the same effect twice on one question.
    round_powerups_used: set[str] = Field(default_factory=set)
    # Players whose next correct answer this question scores 2x (reset each question).
    double_points_active: set[str] = Field(default_factory=set)
    # Extra seconds added to the current round's server timeout by TIME_FREEZE.
    round_extra_secs: float = 0.0
    # Duel only: name → "fast"/"mid"/"slow" speed tier hit this question.
    round_speed_tiers: dict[str, str] = Field(default_factory=dict)
    # Duel only: power-up ids each player has used across the whole match
    # (max 2 per player, no repeats — enforced in websocket.py).
    duel_powerups_used: dict[str, list[str]] = Field(default_factory=dict)

    model_config = {"arbitrary_types_allowed": True}