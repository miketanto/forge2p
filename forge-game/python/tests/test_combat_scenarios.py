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

    def _pass_through(self, env, game):
        """Pass priority (slot 53) until the combat phase advances. Faithful MTG combat
        gives the ACTIVE player priority after attackers/blocks are declared, then the
        defender — so advancing past a combat step takes BOTH players passing, not one.
        Only valid when neither player has a non-Pass action (no instants to cast)."""
        start = game.phase_handler.current_phase
        for _ in range(8):
            if game.phase_handler.current_phase != start:
                return
            env.step(53)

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
        env.step(52) # Confirm attackers
        self._pass_through(env, game)  # active + defender pass → DECLARE_BLOCKERS

        # 2. Bob Blocks
        env.step(10) # Select Goblin (Slot 10)
        env.step(30) # Target Bear (Slot 30)
        env.step(52) # Confirm blocks
        self._pass_through(env, game)  # active + defender pass → COMBAT_DAMAGE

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
        env.step(52) # Confirm attackers
        self._pass_through(env, game)  # active + defender pass → DECLARE_BLOCKERS

        # 2. Bob Blocks
        # Goblin blocks Bear
        env.step(10) # Select Goblin (Slot 10)
        env.step(30) # Target Bear (Slot 30)

        # Wall blocks Spider
        env.step(11) # Select Wall (Slot 11)
        env.step(31) # Target Spider (Slot 31)

        env.step(52) # Confirm blocks
        self._pass_through(env, game)  # active + defender pass → COMBAT_DAMAGE

        # Check Damage
        self.assertEqual(attacker1.damage_marked, 1, "Bear should have 1 damage")
        self.assertEqual(attacker2.damage_marked, 0, "Spider should have 0 damage")
        self.assertEqual(blocker2.damage_marked, 2, "Wall should have 2 damage")
        
        self.assertEqual(blocker1.zone.zone_type, ZoneType.GRAVEYARD, "Goblin should be dead")
        self.assertEqual(blocker2.zone.zone_type, ZoneType.BATTLEFIELD, "Wall should survive")

    def test_defender_gets_post_block_priority_window(self):
        """Faithful MTG: after blocks are declared, the ACTIVE player gets priority, then the
        DEFENDER — so the defender can cast a combat trick AFTER blocks are locked (the
        blow-out window). Previously the defender's block confirmation also spent its priority,
        so no post-block window existed. Here Bob blocks a 2/2 with a 2/2, then pumps it with
        Giant Growth in the post-block window: his blocker survives and kills the attacker."""
        game, p1, p2 = self._create_game()

        attacker = Card(card_id=101, owner_id=1, name="Grizzly Bears", types=("Creature",), power=2, toughness=2)
        attacker.controller_id = 1
        attacker.summoning_sick = False
        p1.zone(ZoneType.BATTLEFIELD).add(attacker)

        blocker = Card(card_id=201, owner_id=2, name="Grizzly Bears", types=("Creature",), power=2, toughness=2)
        blocker.controller_id = 2
        blocker.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(blocker)

        growth = Card(card_id=2001, owner_id=2, name="Giant Growth", types=("Instant",), mana_cost="G")
        growth.target_types = ("Creature",)
        p2.zone(ZoneType.HAND).add(growth)
        forest = Card(card_id=2002, owner_id=2, name="Forest", types=("Land",), mana_production="G")
        forest.controller_id = 2
        p2.zone(ZoneType.BATTLEFIELD).add(forest)

        game.start()
        self._advance_to_declare_attackers(game)
        env = SequentialForge2PEnv(game)
        env.reset()

        # Alice attacks; both pass → declare blockers.
        env.step(10); env.step(52)
        self._pass_through(env, game)
        self.assertEqual(game.phase_handler.current_phase, PhaseType.DECLARE_BLOCKERS)

        # Bob blocks the Bear with his Bear, then confirms.
        env.step(10)  # blocker (P2 board slot 0)
        env.step(30)  # target attacker (opp slot 0)
        env.step(52)  # confirm blocks → ACTIVE (Alice) gets priority first
        self.assertEqual(game.priority_player.player_id, p1.player_id,
                         "active player should receive priority after blocks (MTG 509.3)")

        env.step(53)  # Alice passes → DEFENDER (Bob) now has a post-block window
        self.assertEqual(game.phase_handler.current_phase, PhaseType.DECLARE_BLOCKERS)
        self.assertEqual(game.priority_player.player_id, p2.player_id,
                         "defender must get a priority window AFTER blocks are locked")
        self.assertTrue(env._valid_mask[env.OFFSET_HAND + 0],
                        "the combat trick must be castable in the post-block window")

        # Bob pumps his blocker post-block.
        env.step(0)   # Giant Growth
        env.step(10)  # on his own Bear
        self._pass_through(env, game)  # resolve Growth, pass to combat damage

        self.assertEqual(blocker.zone.zone_type, ZoneType.BATTLEFIELD, "pumped blocker survives")
        self.assertEqual(attacker.zone.zone_type, ZoneType.GRAVEYARD, "attacker dies to the 5/5 blocker")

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
        env.step(52) # Confirm attackers
        self._pass_through(env, game)  # active + defender pass → DECLARE_BLOCKERS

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

        env.step(52) # Confirm blocks → Alice (active) gets post-block priority

        # 3. Alice orders the blockers. Faithful MTG: choosing damage-assignment order is a
        # turn-based action the attacker takes once blocks are locked. Triggered when Alice
        # first passes post-block (Wurm has 3 blockers).
        env.step(53)
        # Order: Wall (32) -> Bear (30) -> Ogre (31)
        # Bob's board from Alice's view: Bear (0->30), Ogre (1->31), Wall (2->32)
        env.step(32) # Wall
        env.step(30) # Bear
        env.step(31) # Ogre

        # Ordering done → Alice keeps priority; active + defender pass → COMBAT_DAMAGE
        self._pass_through(env, game)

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
        Scenario: Stack LIFO - Growth saves Wall from Bolt.
        - Alice attacks with Bear (2/2).
        - Bob blocks with Wall (0/3).
        - After blocks, Alice casts Lightning Bolt on Wall.
        - Bob responds with Giant Growth on Wall.
        - Stack: [Bolt, Growth]. Growth on top.
        - Growth resolves -> Wall becomes (3/6).
        - Bolt resolves -> Wall takes 3 damage -> Survives (3/6 with 3 dmg).
        - Combat Damage: Wall (3/6) deals 3 to Bear -> Bear dies.
                         Bear (2/2) deals 2 to Wall -> Wall at 5 dmg.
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

        # Setup Lands for mana (pools drain on phase change)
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
        env.step(10) # Select Bear (slot 0 of P1 board: Bear=101 < Mountain=1002)
        env.step(52) # Confirm attackers
        self._pass_through(env, game)  # active + defender pass → DECLARE_BLOCKERS

        # 2. Bob Blocks
        env.step(10) # Select Wall (slot 0 of P2 board: Wall=201 < Forest=2002)
        env.step(30) # Target Bear (slot 0 of opp board from P2's view)
        env.step(52) # Confirm blocks (P1 gets priority)

        # 3. Alice casts Lightning Bolt on Wall
        # P1 has priority after Confirm blocks. Mountain available for auto-pay.
        env.step(0)  # Select Bolt from hand (slot 0)
        env.step(30) # Target Wall (slot 0 of opp board from P1's view)
        # Stack: [Bolt]. _register_action(P1) → passes=0

        env.step(53) # P1 passes → P2 gets priority

        # 4. Bob responds with Giant Growth on Wall
        env.step(0)  # Select Growth from hand (slot 0)
        env.step(10) # Target Wall (slot 0 of P2's own board)
        # Stack: [Bolt, Growth]. _register_action(P2) → passes=0

        # 5. Resolve Stack (LIFO: Growth first, then Bolt)
        env.step(53) # P2 passes → P1 gets priority
        env.step(53) # P1 passes → resolve Growth → Wall becomes (3/6)

        env.step(53) # P1 passes → P2 gets priority
        env.step(53) # P2 passes → resolve Bolt → Wall takes 3 dmg → (3/6) with 3 dmg → survives

        # 6. Advance to Combat Damage
        env.step(53) # P1 passes
        env.step(53) # P2 passes → advance to COMBAT_DAMAGE

        # Combat Damage: Bear (2/2) vs Wall (3/6 with 3 dmg)
        # Bear deals 2 to Wall → 5 dmg total. Wall deals 3 to Bear → lethal.
        self.assertEqual(blocker.zone.zone_type, ZoneType.BATTLEFIELD, "Wall should survive (Growth saved it)")
        self.assertEqual(blocker.damage_marked, 5, "Wall should have 5 damage (3 Bolt + 2 Bear)")
        self.assertEqual(attacker.zone.zone_type, ZoneType.GRAVEYARD, "Bear should die (Wall hits for 3 after Growth)")
        self.assertEqual(p2.life, 20, "Bob should take no damage")

    def test_multiblock_stack_interaction(self):
        """
        Scenario: "Bolt the Blocker"
        1. Alice attacks with Craw Wurm (6/4).
        2. Bob blocks with two Grizzly Bears (2/2 each).
        3. Alice orders blockers: Bear A first, then Bear B.
        4. Alice casts Lightning Bolt (3 dmg) on Bear A before combat damage.
        5. Bolt resolves -> Bear A takes 3 damage -> Dies.
        6. Combat Damage -> Wurm (6/4) vs Bear B (2/2) only.
           Wurm deals 2 to Bear B (Lethal).
           Bear B deals 2 to Wurm.
           Wurm survives (2 damage marked). Bear B dies.
        """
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

        # Setup Lands for mana
        mountain = Card(card_id=1002, owner_id=1, name="Mountain", types=("Land",), mana_production="R")
        mountain.controller_id = 1
        p1.zone(ZoneType.BATTLEFIELD).add(mountain)

        game.start()
        self._advance_to_declare_attackers(game)
        env = SequentialForge2PEnv(game)
        env.reset()

        # 1. Alice Attacks with Craw Wurm
        # P1 board sorted by card_id: Wurm(105)=slot0, Mountain(1002)=slot1
        env.step(10) # Select Wurm (slot 0)
        env.step(52) # Confirm attackers
        self._pass_through(env, game)  # active + defender pass → DECLARE_BLOCKERS

        # 2. Bob Blocks with Both Bears
        # P2 board sorted by card_id: Bear A(201)=slot0, Bear B(202)=slot1
        # P2 opp board (P1): Wurm(105)=slot0, Mountain(1002)=slot1
        env.step(10) # Select Bear A (P2 board slot 0)
        env.step(30) # Target Wurm (opp board slot 0)
        env.step(11) # Select Bear B (P2 board slot 1)
        env.step(30) # Target Wurm (opp board slot 0)
        env.step(52) # Confirm blocks → ACTIVE (Alice) gets the first post-block priority

        # 3. Alice "bolts the blocker" in the post-block window. Faithful MTG: the removal/
        # trick window is now BEFORE the combat-damage step (not after ordering). Bear A dies,
        # so the Wurm is left with a single blocker and no manual ordering is needed.
        # P1 opp board (P2): Bear A(201)=slot0, Bear B(202)=slot1
        env.step(0)  # Select Bolt from hand (slot 0)
        env.step(30) # Target Bear A (opp board slot 0)
        env.step(53) # P1 passes → P2 priority
        env.step(53) # P2 passes → resolve Bolt → Bear A dies

        self.assertEqual(bear_a.zone.zone_type, ZoneType.GRAVEYARD, "Bear A should be dead")

        # 4. Both pass → advance to COMBAT_DAMAGE (Wurm now blocked only by Bear B)
        self._pass_through(env, game)

        # 7. Combat Damage: Wurm (6/4) vs Bear B (2/2) only
        # Wurm deals 2 to Bear B (lethal). Bear B deals 2 to Wurm.
        self.assertEqual(bear_b.zone.zone_type, ZoneType.GRAVEYARD, "Bear B should be dead")
        self.assertEqual(wurm.damage_marked, 2, "Wurm should take 2 damage")
        self.assertEqual(wurm.zone.zone_type, ZoneType.BATTLEFIELD, "Wurm should survive")
        self.assertEqual(p2.life, 20, "Bob should take no damage")

if __name__ == "__main__":
    unittest.main()
