import unittest
from forge2p.game import Game
from forge2p.player import Player
from forge2p.card import Card
from forge2p.zone import ZoneType
from forge2p.phase import PhaseType
from forge2p.sequential_env import SequentialForge2PEnv, InteractionState
from forge2p.game_action_util import register_spell_effect, SpellContext, deal_damage

# Define Effects
def giant_growth_effect(context: SpellContext, target: object):
    if isinstance(target, Card) and target.is_creature():
        # Permanent modification for simplicity in this test env
        # In a real engine, this would be a temporary modifier
        if target.power is not None: target.power += 3
        if target.toughness is not None: target.toughness += 3

def lightning_bolt_effect(context: SpellContext, target: object):
    if target:
        deal_damage(target, 3)

# Register Effects
register_spell_effect("Giant Growth", giant_growth_effect)
register_spell_effect("Lightning Bolt", lightning_bolt_effect)

class TestCombatScenarios(unittest.TestCase):
    def _advance_to_declare_attackers(self, game):
        while game.phase_handler.current_phase != PhaseType.DECLARE_ATTACKERS:
            game.pass_priority()

    def _create_game(self):
        p1 = Player(1, "Alice")
        p2 = Player(2, "Bob")
        # Fill Libraries
        for i in range(20):
            p1.zone(ZoneType.LIBRARY).add(Card(card_id=1000+i, owner_id=1, name="Filler", types=("Land",)))
            p2.zone(ZoneType.LIBRARY).add(Card(card_id=2000+i, owner_id=2, name="Filler", types=("Land",)))
        return Game([p1, p2]), p1, p2

    def test_single_combat(self):
        """
        Scenario: Bear (2/2) vs Goblin (1/1).
        Outcome: Goblin dies, Bear takes 1 damage.
        """
        game, p1, p2 = self._create_game()
        
        attacker = Card(card_id=101, owner_id=1, name="Grizzly Bears", types=("Creature",), power=2, toughness=2)
        attacker.controller_id = 1
        attacker.summoning_sick = False
        p1.zone(ZoneType.BATTLEFIELD).add(attacker)
        
        blocker = Card(card_id=201, owner_id=2, name="Goblin", types=("Creature",), power=1, toughness=1)
        blocker.controller_id = 2
        blocker.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(blocker)
        
        game.start()
        self._advance_to_declare_attackers(game)
        env = SequentialForge2PEnv(game)
        env.reset()

        # 1. Alice Attacks
        env.step(10) # Select Bear
        env.step(52) # Confirm
        
        # Pass Priority
        env.step(53) # Alice Pass
        if game.priority_player.player_id == 2:
             env.step(53) # Bob Pass

        # 2. Bob Blocks
        env.step(10) # Select Goblin (Slot 10)
        env.step(30) # Target Bear (Slot 30)
        env.step(52) # Confirm

        # Pass Priority
        env.step(53) # Bob Pass
        if game.priority_player.player_id == 1:
             env.step(53) # Alice Pass

        # Check Damage
        self.assertEqual(attacker.damage_marked, 1, "Bear should have 1 damage")
        self.assertEqual(blocker.zone.zone_type, ZoneType.GRAVEYARD, "Goblin should be dead")

    def test_multi_combat(self):
        """
        Scenario: 
        - Bear (2/2) vs Goblin (1/1) -> Goblin dies, Bear takes 1.
        - Spider (2/4) vs Wall (0/3) -> Wall takes 2, Spider takes 0.
        """
        game, p1, p2 = self._create_game()
        
        attacker1 = Card(card_id=101, owner_id=1, name="Grizzly Bears", types=("Creature",), power=2, toughness=2)
        attacker1.controller_id = 1
        attacker1.summoning_sick = False
        p1.zone(ZoneType.BATTLEFIELD).add(attacker1)

        attacker2 = Card(card_id=102, owner_id=1, name="Giant Spider", types=("Creature",), power=2, toughness=4)
        attacker2.controller_id = 1
        attacker2.summoning_sick = False
        p1.zone(ZoneType.BATTLEFIELD).add(attacker2)
        
        blocker1 = Card(card_id=201, owner_id=2, name="Goblin", types=("Creature",), power=1, toughness=1)
        blocker1.controller_id = 2
        blocker1.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(blocker1)

        blocker2 = Card(card_id=202, owner_id=2, name="Wall of Wood", types=("Creature",), power=0, toughness=3)
        blocker2.controller_id = 2
        blocker2.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(blocker2)
        
        game.start()
        self._advance_to_declare_attackers(game)
        env = SequentialForge2PEnv(game)
        env.reset()

        # 1. Alice Attacks with Both
        env.step(10) # Select Bear
        env.step(11) # Select Spider
        env.step(52) # Confirm
        
        # Pass Priority
        env.step(53) # Alice Pass
        if game.priority_player.player_id == 2:
             env.step(53) # Bob Pass

        # 2. Bob Blocks
        # Goblin blocks Bear
        env.step(10) # Select Goblin (Slot 10)
        env.step(30) # Target Bear (Slot 30)
        
        # Wall blocks Spider
        env.step(11) # Select Wall (Slot 11)
        env.step(31) # Target Spider (Slot 31)
        
        env.step(52) # Confirm

        # Pass Priority
        env.step(53) # Bob Pass
        if game.priority_player.player_id == 1:
             env.step(53) # Alice Pass

        # Check Damage
        self.assertEqual(attacker1.damage_marked, 1, "Bear should have 1 damage")
        self.assertEqual(attacker2.damage_marked, 0, "Spider should have 0 damage")
        self.assertEqual(blocker2.damage_marked, 2, "Wall should have 2 damage")
        
        self.assertEqual(blocker1.zone.zone_type, ZoneType.GRAVEYARD, "Goblin should be dead")
        self.assertEqual(blocker2.zone.zone_type, ZoneType.BATTLEFIELD, "Wall should survive")

    def test_triple_block_ordering(self):
        """
        Scenario: Craw Wurm (6/4) vs Bear (2/2), Ogre (2/2), Wall (0/3).
        Order: Wall -> Bear -> Ogre.
        Outcome: Wall dies (3 dmg), Bear dies (2 dmg), Ogre survives (1 dmg). Wurm dies (4 dmg).
        """
        game, p1, p2 = self._create_game()
        
        attacker = Card(card_id=101, owner_id=1, name="Craw Wurm", types=("Creature",), power=6, toughness=4)
        attacker.controller_id = 1
        attacker.summoning_sick = False
        p1.zone(ZoneType.BATTLEFIELD).add(attacker)
        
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
        
        game.start()
        self._advance_to_declare_attackers(game)
        env = SequentialForge2PEnv(game)
        env.reset()

        # 1. Alice Attacks
        env.step(10) # Select Wurm
        env.step(52) # Confirm
        
        # Pass Priority
        env.step(53) # Alice Pass
        if game.priority_player.player_id == 2:
             env.step(53) # Bob Pass

        # 2. Bob Blocks with All
        # Bear (10) -> Wurm (30)
        env.step(10)
        env.step(30)
        # Ogre (11) -> Wurm (30)
        env.step(11)
        env.step(30)
        # Wall (12) -> Wurm (30)
        env.step(12)
        env.step(30)
        
        env.step(52) # Confirm

        # Pass Priority -> Alice gets priority to Order
        env.step(53) # Bob Pass
        
        # 3. Alice Orders Blockers
        # Alice passes to trigger ordering interception
        env.step(53)
        
        # Order: Wall (32) -> Bear (30) -> Ogre (31)
        # Note: Opponent Board slots relative to Alice.
        # Bob's board: Bear (0->30), Ogre (1->31), Wall (2->32)
        env.step(32) # Wall
        env.step(30) # Bear
        env.step(31) # Ogre
        
        # Alice Passes Priority (to finish ordering/turn)
        # Note: After ordering, we return to NEUTRAL. Alice still has priority?
        # The interception prevents the pass. So we are back in NEUTRAL.
        # Alice needs to pass again to actually proceed to Damage.
        env.step(53)

        # Check Damage
        # Wurm (6 Power)
        # Wall (0/3) takes 3. Remaining 3. (Dies)
        # Bear (2/2) takes 2. Remaining 1. (Dies)
        # Ogre (2/2) takes 1. Remaining 0. (Survives with 1 damage)
        
        self.assertEqual(attacker.damage_marked, 4, "Wurm should have 4 damage")
        self.assertEqual(blocker1.damage_marked, 2, "Bear should have 2 damage")
        self.assertEqual(blocker2.damage_marked, 1, "Ogre should have 1 damage")
        self.assertEqual(blocker3.damage_marked, 3, "Wall should have 3 damage")
        
        self.assertEqual(attacker.zone.zone_type, ZoneType.GRAVEYARD, "Wurm should be dead")
        self.assertEqual(blocker1.zone.zone_type, ZoneType.GRAVEYARD, "Bear should be dead")
        self.assertEqual(blocker2.zone.zone_type, ZoneType.BATTLEFIELD, "Ogre should survive")
        self.assertEqual(blocker3.zone.zone_type, ZoneType.GRAVEYARD, "Wall should be dead")

    def test_stack_interaction(self):
        """
        Scenario: 
        - Alice attacks with Bear (2/2).
        - Bob blocks with Wall (0/3).
        - Bob casts Giant Growth (Instant) on Wall.
        - Alice responds with Lightning Bolt (Instant) on Wall.
        - Stack: [Growth, Bolt].
        - Bolt resolves -> Wall takes 3 damage -> Dies.
        - Growth fizzles.
        """
        game, p1, p2 = self._create_game()
        
        # Setup Board
        attacker = Card(card_id=101, owner_id=1, name="Grizzly Bears", types=("Creature",), power=2, toughness=2)
        attacker.controller_id = 1
        attacker.summoning_sick = False
        p1.zone(ZoneType.BATTLEFIELD).add(attacker)
        
        blocker = Card(card_id=201, owner_id=2, name="Wall of Wood", types=("Creature",), power=0, toughness=3)
        blocker.controller_id = 2
        blocker.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(blocker)
        
        # Setup Hands
        bolt = Card(card_id=1001, owner_id=1, name="Lightning Bolt", types=("Instant",), mana_cost="R")
        bolt.target_types = ("Creature", "Player")
        p1.zone(ZoneType.HAND).add(bolt)
        
        growth = Card(card_id=2001, owner_id=2, name="Giant Growth", types=("Instant",), mana_cost="G")
        growth.target_types = ("Creature",)
        p2.zone(ZoneType.HAND).add(growth)
        
        # Infinite Mana
        p1.mana_pool.add("R", 10)
        p2.mana_pool.add("G", 10)
        
        game.start()
        self._advance_to_declare_attackers(game)
        env = SequentialForge2PEnv(game)
        env.reset()

        # 1. Alice Attacks
        print("\n--- Step 1: Alice Attacks ---")
        env.step(10) # Select Bear
        env.step(52) # Confirm
        
        # Pass Priority
        env.step(53) # Alice Pass
        if game.priority_player.player_id == 2:
             env.step(53) # Bob Pass

        # 2. Bob Blocks
        print("--- Step 2: Bob Blocks ---")
        env.step(10) # Select Wall
        env.step(30) # Target Bear
        
        # Add mana before confirming blocks, so the mask update after confirm sees it.
        p2.mana_pool.add("G", 1) # Add mana for Growth
        p1.mana_pool.add("R", 1) # Add mana for Bolt
        
        env.step(52) # Confirm

        # 3. Priority in Declare Blockers
        # Bob has priority first (Active Player is Alice, so Non-Active Player gets priority first in Declare Blockers? 
        # Actually, usually Active Player gets priority first.
        # Let's check game logic.
        # In `game.py`: `_set_priority(self._defending_player_id)` in DECLARE_BLOCKERS.
        # So Bob (Defender) gets priority first.
        
        # Bob casts Giant Growth on Wall
        # Hand is Slot 0-9. Growth is at index 0 -> Slot 0.
        print("--- Step 3: Bob casts Giant Growth ---")
        env.step(0) # Select Growth
        # Target Wall (My Board, Slot 10)
        env.step(10) 
        
        # Stack: [Growth]
        # Priority is with Bob (Caster retains priority).
        env.step(53) # Bob Pass
        
        # Priority passes to Alice.
        
        # Alice casts Lightning Bolt on Wall
        # Hand is Slot 0. Bolt is at index 0 -> Slot 0.
        print("--- Step 4: Alice responds with Lightning Bolt ---")
        env.step(0) # Select Bolt
        # Target Wall (Opp Board, Slot 30)
        # Note: Wall is 201. Alice sees it in Opp Board.
        # Opp Board starts at 30. Wall is the only card there? No, Bob has lands in library but not on board.
        # Wall is at index 0 of Bob's board -> Slot 30.
        env.step(30)
        
        # Stack: [Growth, Bolt]
        
        # 4. Resolve Stack
        print("--- Step 5: Resolving Stack (Bolt) ---")
        env.step(53) # Alice Pass
        env.step(53) # Bob Pass
        
        # Bolt resolves. Wall takes 3 damage.
        # State-based actions check -> Wall dies.
        # Note: StateBasedActions resets damage when moving to Graveyard.
        
        print(f"Wall Zone: {blocker.zone.zone_type}")
        self.assertEqual(blocker.zone.zone_type, ZoneType.GRAVEYARD, "Wall should be dead")
        self.assertEqual(blocker.damage_marked, 0, "Damage should be reset in Graveyard")
        
        # Stack: [Growth]
        # Alice passes
        print("--- Step 6: Resolving Stack (Growth - Fizzles) ---")
        env.step(53) # Alice Pass
        env.step(53) # Bob Pass
        
        # Growth resolves. Target is invalid. Should fizzle.
        # (Our simple engine might raise error or just do nothing)
        
        # Pass to Damage Phase
        print("--- Step 7: Combat Damage ---")
        env.step(53) # Alice Pass
        env.step(53) # Bob Pass
        
        # Combat Damage
        # Bear is blocked, but blocker is gone.
        # Unless Trample, 0 damage to player.
        # 0 damage to blocker (it's gone).
        
        print(f"Bear Damage: {attacker.damage_marked}")
        print(f"Bob Life: {p2.life}")
        self.assertEqual(attacker.damage_marked, 0, "Bear should take no damage")
        self.assertEqual(p2.life, 20, "Bob should take no damage")

    def test_multiblock_stack_interaction(self):
        """
        Scenario: "Save the Wurm"
        1. Alice attacks with Craw Wurm (6/4).
        2. Bob blocks with two Grizzly Bears (2/2 each).
        3. Alice orders blockers: Bear A, then Bear B.
        4. Bob casts Giant Growth (+3/+3) on Bear A to save it and kill Wurm.
           (If successful: Bear A becomes 5/5. Total power 7. Wurm dies.)
        5. Alice responds with Lightning Bolt (3 dmg) on Bear A.
        6. Stack: [Growth (Target: Bear A), Bolt (Target: Bear A)].
        7. Bolt resolves -> Bear A takes 3 damage -> Dies.
        8. Growth resolves -> Fizzles.
        9. Combat Damage -> Wurm (6/4) vs Bear B (2/2).
           Wurm deals 2 to Bear B (Lethal).
           Bear B deals 2 to Wurm.
           Wurm survives (2 damage marked). Bear B dies.
        """
        print("\n=== Test: Multi-Block Stack Interaction ===")
        game, p1, p2 = self._create_game()
        
        # Setup Board
        wurm = Card(card_id=105, owner_id=1, name="Craw Wurm", types=("Creature",), power=6, toughness=4)
        wurm.controller_id = 1
        wurm.summoning_sick = False
        p1.zone(ZoneType.BATTLEFIELD).add(wurm)
        
        bear_a = Card(card_id=201, owner_id=2, name="Grizzly Bears A", types=("Creature",), power=2, toughness=2)
        bear_a.controller_id = 2
        bear_a.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(bear_a)
        
        bear_b = Card(card_id=202, owner_id=2, name="Grizzly Bears B", types=("Creature",), power=2, toughness=2)
        bear_b.controller_id = 2
        bear_b.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(bear_b)
        
        # Setup Hands
        bolt = Card(card_id=1001, owner_id=1, name="Lightning Bolt", types=("Instant",), mana_cost="R")
        bolt.target_types = ("Creature", "Player")
        p1.zone(ZoneType.HAND).add(bolt)
        
        growth = Card(card_id=2001, owner_id=2, name="Giant Growth", types=("Instant",), mana_cost="G")
        growth.target_types = ("Creature",)
        p2.zone(ZoneType.HAND).add(growth)
        
        # Setup Lands (instead of Infinite Mana)
        mountain = Card(card_id=1002, owner_id=1, name="Mountain", types=("Land",), mana_production="R")
        mountain.controller_id = 1
        p1.zone(ZoneType.BATTLEFIELD).add(mountain)
        
        forest = Card(card_id=2002, owner_id=2, name="Forest", types=("Land",), mana_production="G")
        forest.controller_id = 2
        p2.zone(ZoneType.BATTLEFIELD).add(forest)
        
        game.start()
        self._advance_to_declare_attackers(game)
        env = SequentialForge2PEnv(game)
        env.reset()

        # 1. Alice Attacks
        print("--- Step 1: Alice Attacks with Craw Wurm ---")
        env.step(10) # Select Wurm (Slot 10)
        env.step(52) # Confirm
        
        # Pass Priority
        env.step(53) # Alice Pass
        if game.priority_player.player_id == 2:
             env.step(53) # Bob Pass

        # 2. Bob Blocks with Both Bears
        print("--- Step 2: Bob Blocks with Both Bears ---")
        # Select Bear A (Slot 10 on P2 board) -> Target Wurm (Slot 30 on P2 view)
        env.step(10) 
        env.step(30)
        
        # Select Bear B (Slot 11 on P2 board) -> Target Wurm (Slot 30 on P2 view)
        env.step(11)
        env.step(30)
        
        env.step(52) # Confirm Blocks

        # 3. Priority in Declare Blockers
        # Bob gets priority first.
        print("--- Step 3: Bob casts Giant Growth on Bear A ---")
        # Bob casts Giant Growth (Hand Slot 0) on Bear A (My Board Slot 10)
        env.step(0)
        env.step(10)
        
        # Stack: [Growth]
        # Bob passes priority
        env.step(53)
        
        # 4. Alice Responds
        print("--- Step 4: Alice responds with Lightning Bolt on Bear A ---")
        # Alice casts Bolt (Hand Slot 0) on Bear A (Opp Board Slot 30)
        env.step(0)
        env.step(30)
        
        # Stack: [Growth, Bolt]
        print(f"Stack size before resolve: {len(game.stack)}")
        print(f"Stack content: {[c.name for c in game.stack]}")
        if len(game.stack) > 0:
            print(f"Top of stack: {game.stack.top().name}")
        
        # 5. Resolve Stack
        print("--- Step 5: Resolving Stack (Bolt) ---")
        env.step(53) # Alice Pass
        env.step(53) # Bob Pass
        
        # Bolt resolves -> Bear A dies.
        print(f"Bear A Damage: {bear_a.damage_marked}")
        print(f"Bear A Zone: {bear_a.zone.zone_type}")
        self.assertEqual(bear_a.zone.zone_type, ZoneType.GRAVEYARD, "Bear A should be dead")
        
        print("--- Step 6: Resolving Stack (Growth - Fizzles) ---")
        env.step(53) # Alice Pass
        env.step(53) # Bob Pass
        
        # 6. Ordering (Skipped because Bear A is dead)
        # Alice passes priority to proceed to damage.
        # Since only 1 blocker remains, no ordering interception happens.
        print("--- Step 7: Proceed to Damage (No Ordering needed) ---")
        env.step(53) # Bob Pass (Stack empty)
        env.step(53) # Alice Pass (Stack empty -> Intercept check -> No multi-blockers -> Advance Phase)
        
        # 7. Combat Damage
        print("--- Step 8: Combat Damage ---")
        # Damage happens immediately on phase change.
        
        # Wurm (6/4) vs Bear B (2/2).
        # Wurm deals 2 to Bear B (Lethal).
        # Bear B deals 2 to Wurm.
        
        print(f"Bear B Zone: {bear_b.zone.zone_type}")
        print(f"Wurm Damage: {wurm.damage_marked}")
        
        self.assertEqual(bear_b.zone.zone_type, ZoneType.GRAVEYARD, "Bear B should be dead")
        self.assertEqual(wurm.damage_marked, 2, "Wurm should take 2 damage")
        self.assertEqual(wurm.zone.zone_type, ZoneType.BATTLEFIELD, "Wurm should survive")
        self.assertEqual(p2.life, 20, "Bob should take no damage")
        env.step(53) # Bob Pass
        
        # Wurm (6/4) vs Bear B (2/2).
        # Wurm deals 2 to Bear B (Lethal).
        # Bear B deals 2 to Wurm.
        
        print(f"Bear B Zone: {bear_b.zone.zone_type}")
        print(f"Wurm Damage: {wurm.damage_marked}")
        
        self.assertEqual(bear_b.zone.zone_type, ZoneType.GRAVEYARD, "Bear B should be dead")
        self.assertEqual(wurm.damage_marked, 2, "Wurm should take 2 damage")
        self.assertEqual(wurm.zone.zone_type, ZoneType.BATTLEFIELD, "Wurm should survive")
        self.assertEqual(p2.life, 20, "Bob should take no damage")

if __name__ == "__main__":
    unittest.main()
