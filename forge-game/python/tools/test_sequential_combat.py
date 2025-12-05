"""Test script for SequentialForge2PEnv Combat."""

from forge2p.game import Game
from forge2p.player import Player
from forge2p.card import Card
from forge2p.zone import ZoneType
from forge2p.phase import PhaseType
from forge2p.sequential_env import SequentialForge2PEnv, InteractionState

def build_combat_scenario():
    p1 = Player(1, "Alice")
    p2 = Player(2, "Bob")
    
    # Alice has a 6/4 Craw Wurm
    attacker = Card(card_id=101, owner_id=1, name="Craw Wurm", types=("Creature",), power=6, toughness=4)
    attacker.controller_id = 1
    attacker.summoning_sick = False
    p1.zone(ZoneType.BATTLEFIELD).add(attacker)
    
    # Bob has 3 blockers: 2/2 Bear, 2/2 Ogre, 0/3 Wall
    blocker1 = Card(card_id=201, owner_id=2, name="Grizzly Bears", types=("Creature",), power=2, toughness=2)
    blocker1.controller_id = 2
    blocker1.summoning_sick = False
    p2.zone(ZoneType.BATTLEFIELD).add(blocker1)

    blocker2 = Card(card_id=202, owner_id=2, name="Gray Ogre", types=("Creature",), power=2, toughness=2)
    blocker2.controller_id = 2
    blocker2.summoning_sick = False
    p2.zone(ZoneType.BATTLEFIELD).add(blocker2)

    blocker3 = Card(card_id=203, owner_id=2, name="Wall of Wood", types=("Creature",), power=0, toughness=3)
    blocker3.controller_id = 2
    blocker3.summoning_sick = False
    p2.zone(ZoneType.BATTLEFIELD).add(blocker3)
    
    # Fill Libraries to prevent deck out
    for i in range(20):
        p1.zone(ZoneType.LIBRARY).add(Card(card_id=1000+i, owner_id=1, name="Filler", types=("Land",)))
        p2.zone(ZoneType.LIBRARY).add(Card(card_id=2000+i, owner_id=2, name="Filler", types=("Land",)))

    game = Game([p1, p2])
    game.start()
    
    # Turn 1: Alice. UNTAP -> UPKEEP -> DRAW -> MAIN1 -> BEGIN_COMBAT -> DECLARE_ATTACKERS
    while game.phase_handler.current_phase != PhaseType.DECLARE_ATTACKERS:
        game.pass_priority()
        
    return game, attacker, blocker1, blocker2, blocker3

def test_combat():
    print("Initializing Combat Scenario (Triple Block)...")
    game, attacker, blocker1, blocker2, blocker3 = build_combat_scenario()
    env = SequentialForge2PEnv(game)
    
    obs, info = env.reset()
    mask = info["action_mask"]
    
    print(f"Phase: {game.phase_handler.current_phase.name}")
    
    # Alice's Board:
    # Slot 10: Craw Wurm (101)
    
    if not mask[10]:
        print("ERROR: Attacker should be selectable")
        return

    # 1. Alice Selects Attacker
    print("\nAction: Alice Selects Craw Wurm (Slot 10)")
    env.step(10)
    
    # 2. Alice Confirms Attack
    print("\nAction: Alice Confirms Attack (Slot 52)")
    env.step(52)
    
    # Pass priority to advance to Blockers
    if game.phase_handler.current_phase == PhaseType.DECLARE_ATTACKERS:
        print("Still in DECLARE_ATTACKERS, passing priority...")
        env.step(53) # Alice passes
        if game.priority_player.player_id == 2:
             env.step(53) # Bob passes
             
    # Should now be DECLARE_BLOCKERS, Priority Bob
    print(f"Phase: {game.phase_handler.current_phase.name}")
    
    # Bob's Board (My Board):
    # Slot 10: Bear (201)
    # Slot 11: Ogre (202)
    # Slot 12: Wall (203)
    
    # Opponent's Board (Opp Board):
    # Slot 30: Craw Wurm (101)

    # 3. Bob Blocks with Bear
    print("\nAction: Bob Selects Bear (Slot 10)")
    env.step(10)
    print("\nAction: Bob Targets Wurm (Slot 30)")
    env.step(30)

    # 4. Bob Blocks with Ogre
    print("\nAction: Bob Selects Ogre (Slot 11)")
    env.step(11)
    print("\nAction: Bob Targets Wurm (Slot 30)")
    env.step(30)

    # 5. Bob Blocks with Wall
    print("\nAction: Bob Selects Wall (Slot 12)")
    env.step(12)
    print("\nAction: Bob Targets Wurm (Slot 30)")
    env.step(30)
    
    print(f"Pending Blocks: {env._pending_blocks}")
    
    if len(env._pending_blocks) != 3:
        print("ERROR: Should have 3 pending blocks")

    # 6. Bob Confirms Blocks
    print("\nAction: Bob Confirms Blocks (Slot 52)")
    env.step(52)
    
    # Pass priority to advance to Damage
    if game.phase_handler.current_phase == PhaseType.DECLARE_BLOCKERS:
        print("Still in DECLARE_BLOCKERS, passing priority...")
        env.step(53) # Pass
        
        # Alice gets priority. She can now order blockers.
        if game.priority_player.player_id == 1:
             print("Alice has priority. Checking for ordering opportunity...")
             # Alice selects the Wurm (Slot 10) to order blockers
             print("\nAction: Alice Selects Wurm (Slot 10) to Order Blockers")
             env.step(10)
             
             if env._interaction_state == InteractionState.ORDER_BLOCKERS:
                 print("State: ORDER_BLOCKERS")
                 # Order: Wall (Slot 32) -> Bear (Slot 30) -> Ogre (Slot 31)
                 # Note: Opponent Board slots relative to Alice.
                 # Bob's board: Bear (0->30), Ogre (1->31), Wall (2->32)
                 
                 print("\nAction: Alice Orders Wall First (Slot 32)")
                 env.step(32)
                 print("\nAction: Alice Orders Bear Second (Slot 30)")
                 env.step(30)
                 print("\nAction: Alice Orders Ogre Third (Slot 31)")
                 env.step(31)
                 
                 print("Ordering Complete. State should be NEUTRAL.")
                 if env._interaction_state != InteractionState.NEUTRAL:
                     print(f"ERROR: State is {env._interaction_state}")
             else:
                 print("ERROR: Should have entered ORDER_BLOCKERS state")

             env.step(53) # Alice passes
             
    print(f"Phase: {game.phase_handler.current_phase.name}")
    
    # 7. Resolve Damage
    if game.phase_handler.current_phase == PhaseType.COMBAT_DAMAGE:
        print("In COMBAT_DAMAGE phase. Resolving damage...")
        
    # Expected Outcome with NEW Order (Wall -> Bear -> Ogre):
    # Wurm (6 Power).
    # Wall (0/3) takes 3. Remaining 3. (Dies)
    # Bear (2/2) takes 2. Remaining 1. (Dies)
    # Ogre (2/2) takes 1. Remaining 0. (Survives with 1 damage)
    
    print(f"Wurm Damage: {attacker.damage_marked} (Expected: 4)")
    print(f"Bear Damage: {blocker1.damage_marked} (Expected: 2)")
    print(f"Ogre Damage: {blocker2.damage_marked} (Expected: 1)")
    print(f"Wall Damage: {blocker3.damage_marked} (Expected: 3)")
    
    print(f"Wurm Zone: {attacker.zone.zone_type.name if attacker.zone else 'None'}")
    print(f"Bear Zone: {blocker1.zone.zone_type.name if blocker1.zone else 'None'}")
    print(f"Ogre Zone: {blocker2.zone.zone_type.name if blocker2.zone else 'None'}")
    print(f"Wall Zone: {blocker3.zone.zone_type.name if blocker3.zone else 'None'}")
    
    if attacker.zone.zone_type != ZoneType.GRAVEYARD:
        print("ERROR: Wurm should be dead")
    else:
        print("SUCCESS: Wurm died!")

    if blocker1.zone.zone_type != ZoneType.GRAVEYARD:
        print("ERROR: Bear should be dead")
    else:
        print("SUCCESS: Bear died!")

    if blocker2.zone.zone_type != ZoneType.BATTLEFIELD:
        print("ERROR: Ogre should survive")
    else:
        print("SUCCESS: Ogre survived!")

    if blocker3.zone.zone_type != ZoneType.GRAVEYARD:
        print("ERROR: Wall should be dead")
    else:
        print("SUCCESS: Wall died!")

if __name__ == "__main__":
    test_combat()
