import unittest
from forge2p.game import Game
from forge2p.player import Player
from forge2p.card import Card
from forge2p.zone import ZoneType
from forge2p.phase import PhaseType
from forge2p.sequential_env import SequentialForge2PEnv

class TestCombatBuffs(unittest.TestCase):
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

    def test_buffed_unblocked_damage(self):
        """
        Scenario: Raging Goblin (1/1) gets a +1/+1 counter.
        Attacks unblocked.
        Outcome: Opponent takes 2 damage (not 1).
        """
        game, p1, p2 = self._create_game()
        
        attacker = Card(card_id=101, owner_id=1, name="Raging Goblin", types=("Creature",), power=1, toughness=1)
        attacker.controller_id = 1
        attacker.summoning_sick = False
        p1.zone(ZoneType.BATTLEFIELD).add(attacker)
        
        # Apply Buff manually (simulating Battlegrowth resolution)
        attacker.add_counters("P1P1", 1)
        
        # Verify effective stats
        self.assertEqual(attacker.effective_power, 2)
        self.assertEqual(attacker.effective_toughness, 2)
        
        game.start()
        self._advance_to_declare_attackers(game)
        env = SequentialForge2PEnv(game)
        env.reset()

        # 1. Alice Attacks
        # Slot 10 is the first card on my board
        env.step(10) # Select Goblin
        env.step(52) # Confirm
        
        # Pass Priority (Alice)
        env.step(53) 
        # Pass Priority (Bob)
        env.step(53)

        # Declare Blockers Phase
        # Bob passes (no blocks)
        env.step(53)
        # Alice passes
        env.step(53)
        
        # Combat Damage Phase happens automatically after passes
        
        # Check Damage
        # Starting life is 20. Should be 18.
        self.assertEqual(p2.life, 18, f"Opponent should take 2 damage from 1/1 with +1/+1 counter. Life is {p2.life}")

    def test_buffed_survival(self):
        """
        Scenario: Raging Goblin (1/1) gets a +1/+1 counter (becomes 2/2).
        Blocked by a 1/1.
        Outcome: Goblin survives (1 damage marked on 2 toughness).
        """
        game, p1, p2 = self._create_game()
        
        attacker = Card(card_id=101, owner_id=1, name="Raging Goblin", types=("Creature",), power=1, toughness=1)
        attacker.controller_id = 1
        attacker.summoning_sick = False
        p1.zone(ZoneType.BATTLEFIELD).add(attacker)
        
        blocker = Card(card_id=201, owner_id=2, name="Soldier", types=("Creature",), power=1, toughness=1)
        blocker.controller_id = 2
        blocker.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(blocker)
        
        # Apply Buff
        attacker.add_counters("P1P1", 1)
        
        game.start()
        self._advance_to_declare_attackers(game)
        env = SequentialForge2PEnv(game)
        env.reset()

        # 1. Alice Attacks
        env.step(10) # Select Goblin
        env.step(52) # Confirm attackers
        # Faithful combat: active player gets priority after declaring, then defender;
        # both pass to reach DECLARE_BLOCKERS.
        env.step(53)
        env.step(53)

        # 2. Bob Blocks
        # Bob is priority player now
        # print(f"Phase: {game.phase_handler.current_phase}")
        # print(f"Priority Player: {game.priority_player.name}")
        # print(f"Bob's Board: {[c.name for c in p2.zone(ZoneType.BATTLEFIELD)]}")
        # print(f"Attackers: {[c.name for c in game.combat.attackers()]}")
        
        env.step(10) # Select Soldier (Slot 10 on Bob's board)
        env.step(30) # Target Goblin (Slot 30 on Opponent's board relative to Bob)
        env.step(52) # Confirm

        # Pass Priority
        env.step(53)
        env.step(53)

        # Check Outcome
        self.assertEqual(attacker.damage_marked, 1)
        self.assertEqual(attacker.zone.zone_type, ZoneType.BATTLEFIELD, "Buffed Goblin should survive 1 damage")
        self.assertEqual(blocker.zone.zone_type, ZoneType.GRAVEYARD, "Soldier should die from 2 damage")

    def test_buffed_lethal_power(self):
        """
        Scenario: Raging Goblin (1/1) gets a +1/+1 counter (becomes 2/2).
        Blocked by a 0/2 Wall.
        Outcome: Wall dies (takes 2 damage).
        """
        game, p1, p2 = self._create_game()
        
        attacker = Card(card_id=101, owner_id=1, name="Raging Goblin", types=("Creature",), power=1, toughness=1)
        attacker.controller_id = 1
        attacker.summoning_sick = False
        p1.zone(ZoneType.BATTLEFIELD).add(attacker)
        
        blocker = Card(card_id=201, owner_id=2, name="Wall", types=("Creature",), power=0, toughness=2)
        blocker.controller_id = 2
        blocker.summoning_sick = False
        p2.zone(ZoneType.BATTLEFIELD).add(blocker)
        
        # Apply Buff
        attacker.add_counters("P1P1", 1)
        
        game.start()
        self._advance_to_declare_attackers(game)
        env = SequentialForge2PEnv(game)
        env.reset()

        # 1. Alice Attacks
        env.step(10) 
        env.step(52) # Confirm attackers
        # Faithful combat: active player gets priority after declaring, then defender;
        # both pass to reach DECLARE_BLOCKERS.
        env.step(53)
        env.step(53)

        # 2. Bob Blocks
        env.step(10) 
        env.step(30) 
        env.step(52) 

        # Pass Priority
        env.step(53)
        env.step(53)

        # Check Outcome
        self.assertEqual(blocker.zone.zone_type, ZoneType.GRAVEYARD, "Wall (2 toughness) should die from 2 damage")

    def test_cast_battlegrowth(self):
        """
        Scenario: Cast Battlegrowth on Raging Goblin.
        Outcome: Goblin gets +1/+1 counter.
        """
        game, p1, p2 = self._create_game()
        
        goblin = Card(card_id=101, owner_id=1, name="Raging Goblin", types=("Creature",), power=1, toughness=1)
        goblin.controller_id = 1
        p1.zone(ZoneType.BATTLEFIELD).add(goblin)
        
        battlegrowth = Card(card_id=102, owner_id=1, name="Battlegrowth", types=("Instant",), target_types=("Creature",), mana_cost="R")
        p1.zone(ZoneType.HAND).add(battlegrowth)
        p1.mana_pool.add("R")
        
        game.start()
        # Advance to Main Phase
        while game.phase_handler.current_phase != PhaseType.MAIN_PRECOMBAT:
            game.pass_priority()
            
        p1.mana_pool.add("R")
            
        env = SequentialForge2PEnv(game)
        env.reset()
        
        # 1. Cast Battlegrowth (Slot 0 in Hand)
        env.step(0) 
        # 2. Target Goblin (Slot 10 in My Board)
        env.step(10)
        
        # Stack is now [Battlegrowth]. Priority passes to Bob.
        # Bob passes.
        env.step(53)
        # Alice passes.
        env.step(53)
        
        # Spell resolves.
        self.assertEqual(goblin.counters.get("P1P1", 0), 1, "Goblin should have 1 P1P1 counter")
        self.assertEqual(goblin.effective_power, 2)

    def test_counters_persist(self):
        """
        Scenario: Cast Battlegrowth, pass turn.
        Outcome: Counters remain on the creature.
        """
        game, p1, p2 = self._create_game()
        
        goblin = Card(card_id=101, owner_id=1, name="Raging Goblin", types=("Creature",), power=1, toughness=1)
        goblin.controller_id = 1
        p1.zone(ZoneType.BATTLEFIELD).add(goblin)
        
        # Apply Buff
        goblin.add_counters("P1P1", 1)
        
        game.start()
        
        # Advance Turn (Pass through all phases)
        current_turn = game.phase_handler.turn_number
        while game.phase_handler.turn_number == current_turn:
            game.pass_priority()
            
        # It is now Turn 2
        self.assertEqual(game.phase_handler.turn_number, current_turn + 1)
        self.assertEqual(goblin.counters.get("P1P1", 0), 1, "Counters should persist across turns")
        self.assertEqual(goblin.effective_power, 2, "Effective power should still be 2")

    def test_buffed_damage_next_turn(self):
        """
        Scenario: Raging Goblin (1/1) gets a +1/+1 counter.
        Pass turn.
        Next turn, attacks unblocked.
        Outcome: Opponent takes 2 damage.
        """
        game, p1, p2 = self._create_game()
        
        attacker = Card(card_id=101, owner_id=1, name="Raging Goblin", types=("Creature",), power=1, toughness=1)
        attacker.controller_id = 1
        attacker.summoning_sick = False
        p1.zone(ZoneType.BATTLEFIELD).add(attacker)
        
        # Apply Buff
        attacker.add_counters("P1P1", 1)
        
        game.start()
        
        # Advance Turn (Pass through all phases of Turn 1)
        current_turn = game.phase_handler.turn_number
        while game.phase_handler.turn_number == current_turn:
            game.pass_priority()
            
        # It is now Turn 2. Active player is Bob (Player 2).
        # Bob passes turn.
        current_turn = game.phase_handler.turn_number
        while game.phase_handler.turn_number == current_turn:
            game.pass_priority()
            
        # It is now Turn 3. Active player is Alice (Player 1).
        self.assertEqual(game.phase_handler.turn_number, 3)
        self.assertEqual(game.active_player.player_id, 1)
        
        # Advance to Declare Attackers
        self._advance_to_declare_attackers(game)
        
        env = SequentialForge2PEnv(game)
        env.reset()

        # 1. Alice Attacks
        env.step(10) # Select Goblin
        env.step(52) # Confirm
        
        # Pass Priority
        env.step(53) 
        env.step(53)

        # Declare Blockers (None)
        env.step(53)
        env.step(53)
        
        # Check Damage
        # Starting life 20. Should be 18.
        self.assertEqual(p2.life, 18, f"Opponent should take 2 damage on Turn 3. Life is {p2.life}")

if __name__ == '__main__':
    unittest.main()
