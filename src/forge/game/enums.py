from enum import Enum, auto

class ZoneType(Enum):
    LIBRARY = auto()
    HAND = auto()
    GRAVEYARD = auto()
    BATTLEFIELD = auto()
    STACK = auto()
    EXILE = auto()
    COMMAND = auto()

class PhaseType(str, Enum):
    UNTAP = "Untap"
    UPKEEP = "Upkeep"
    DRAW = "Draw"
    MAIN1 = "Main1"
    COMBAT_BEGIN = "Combat_Begin"
    COMBAT_DECLARE_ATTACKERS = "Combat_Declare_Attackers"
    COMBAT_DECLARE_BLOCKERS = "Combat_Declare_Blockers"
    COMBAT_DAMAGE = "Combat_Damage"
    COMBAT_END = "Combat_End"
    MAIN2 = "Main2"
    END_OF_TURN = "End_Of_Turn"
    CLEANUP = "Cleanup"
