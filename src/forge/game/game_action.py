from forge.game.card import Card
from forge.game.zone import Zone
from forge.game.enums import ZoneType, PhaseType

class GameAction:
    def __init__(self, game):
        self.game = game

    def change_zone(self, card: Card, source_zone: Zone, dest_zone: Zone):
        if card in source_zone.cards:
            source_zone.remove_card(card)
            dest_zone.add_card(card)
            
            # Triggers
            # ETB
            if dest_zone.type == ZoneType.BATTLEFIELD:
                if card.etb_effects:
                    from forge.game.ability import Ability
                    from forge.game.stack import AbilityStackObject
                    ability = Ability(card, card.etb_effects, card.etb_target_spec)
                    self.game.stack.push(AbilityStackObject(ability))
            
            # LTB / Dies
            if source_zone.type == ZoneType.BATTLEFIELD:
                if card.ltb_effects:
                    from forge.game.ability import Ability
                    from forge.game.stack import AbilityStackObject
                    ability = Ability(card, card.ltb_effects, card.ltb_target_spec)
                    self.game.stack.push(AbilityStackObject(ability))
                
                if dest_zone.type == ZoneType.GRAVEYARD and card.dies_effects:
                    from forge.game.ability import Ability
                    from forge.game.stack import AbilityStackObject
                    ability = Ability(card, card.dies_effects, card.dies_target_spec)
                    self.game.stack.push(AbilityStackObject(ability))
        else:
            # This might happen if the card was already moved
            pass

    def tap_card(self, card: Card):
        card.tap()

    def untap_card(self, card: Card):
        card.untap()

    def play_land(self, card: Card, player):
        if "Land" not in card.types:
            return False
            
        source_zone = player.zones[ZoneType.HAND]
        dest_zone = player.zones[ZoneType.BATTLEFIELD]
        
        if card in source_zone.cards:
            self.change_zone(card, source_zone, dest_zone)
            return True
        return False

    def can_cast(self, card: Card, player) -> bool:
        # Check if card is in Hand
        if card not in player.zones[ZoneType.HAND].cards:
            return False
            
        # Check if player has priority
        priority_player = self.game.players[self.game.phase_handler.priority_player_index]
        if player != priority_player:
            return False
            
        # Check mana
        if not player.can_pay_mana(card.mana_cost):
            return False
            
        # Check if it's a land (cannot be cast)
        if "Land" in card.types:
            return False
            
        # Timing restrictions
        is_instant = "Instant" in card.types
        
        if is_instant:
            return True
            
        # Sorcery speed checks
        # 1. Must be active player
        active_player = self.game.players[self.game.phase_handler.active_player_index]
        if player != active_player:
            return False
            
        # 2. Stack must be empty
        if len(self.game.stack.cards) > 0:
            return False
            
        # 3. Must be Main Phase
        current_phase = self.game.phase_handler.current_phase
        if current_phase not in [PhaseType.MAIN1, PhaseType.MAIN2]:
            return False
        
        return True

    def cast_spell(self, card: Card, player, targets: list = None) -> bool:
        if not self.can_cast(card, player):
            return False
            
        # Validate targets
        if card.target_spec:
            if not targets:
                return False # Targets required but not provided
            
            # For now, assume single target spec means single target required
            # TODO: Support multiple targets
            if len(targets) != 1:
                return False
                
            for target in targets:
                if not card.target_spec.is_valid(target, self.game, card):
                    return False
            
            card.targets = targets
        elif targets:
            return False # Targets provided but not required
            
        # Pay mana
        player.pay_mana(card.mana_cost)
        
        # Move to Stack
        source_zone = player.zones[ZoneType.HAND]
        dest_zone = self.game.stack 
        
        self.change_zone(card, source_zone, self.game.stack)
        
        # Cast Triggers
        if card.on_cast_effects:
            from forge.game.ability import Ability
            from forge.game.stack import AbilityStackObject
            ability = Ability(card, card.on_cast_effects, card.on_cast_target_spec)
            self.game.stack.push(AbilityStackObject(ability))
        
        # Casting a spell resets priority passed count
        self.game.phase_handler.priority_passed_count = 0
        
        return True

    def activate_ability(self, ability, player, targets: list = None) -> bool:
        # Check if player has priority
        priority_player = self.game.players[self.game.phase_handler.priority_player_index]
        if player != priority_player:
            return False

        # Check timing
        if ability.sorcery_speed:
            # 1. Must be active player
            active_player = self.game.players[self.game.phase_handler.active_player_index]
            if player != active_player:
                return False
            
            # 2. Stack must be empty
            if len(self.game.stack.items) > 0:
                return False
            
            # 3. Must be Main Phase
            current_phase = self.game.phase_handler.current_phase
            if current_phase not in [PhaseType.MAIN1, PhaseType.MAIN2]:
                return False

        # Check costs
        # Mana
        if not player.can_pay_mana(ability.mana_cost):
            return False
            
        # Tap
        if ability.tap_cost:
            if ability.source.is_tapped:
                return False
            # TODO: Check summoning sickness for creatures

        # Sacrifice
        if ability.sacrifice_cost:
            # Source must be on battlefield
            if ability.source not in player.zones[ZoneType.BATTLEFIELD].cards:
                return False

        # Validate targets
        if ability.target_spec:
            if not targets:
                return False
            if len(targets) != 1: # Assuming single target for now
                return False
            for target in targets:
                if not ability.target_spec.is_valid(target, self.game, ability.source):
                    return False
            ability.targets = targets
        elif targets:
            return False

        # Pay costs
        player.pay_mana(ability.mana_cost)
        
        if ability.tap_cost:
            ability.source.tap()
            
        if ability.sacrifice_cost:
            source_zone = player.zones[ZoneType.BATTLEFIELD]
            dest_zone = player.zones[ZoneType.GRAVEYARD]
            self.change_zone(ability.source, source_zone, dest_zone)

        # Push to stack
        from forge.game.stack import AbilityStackObject
        self.game.stack.push(AbilityStackObject(ability))
        
        # Reset priority passed count
        self.game.phase_handler.priority_passed_count = 0
        
        return True

    def declare_attacker(self, creature: Card):
        # Check if creature can attack
        if creature.is_tapped:
            return False
            
        if "Creature" not in creature.types:
            return False
            
        # TODO: Summoning sickness check
        
        self.game.combat.declare_attacker(creature)
        
        if "Vigilance" not in creature.keywords:
            creature.tap()
            
        return True

    def check_state_effects(self):
        # 704.5f If a creature has toughness 0 or less, it's put into its owner's graveyard.
        # Regeneration cannot replace this event.
        
        # We need to collect all creatures with <= 0 toughness first to avoid modifying 
        # the collection while iterating if we were iterating over the zone directly.
        # However, we are iterating over players.
        
        cards_to_die = []
        
        for player in self.game.players:
            battlefield = player.zones[ZoneType.BATTLEFIELD]
            for card in battlefield.cards:
                if "Creature" in card.types:
                    # Check for 0 toughness OR lethal damage
                    if card.toughness <= 0:
                        cards_to_die.append(card)
                    elif (card.damage >= card.toughness or card.received_deathtouch_damage) and card.toughness > 0:
                        if "Indestructible" not in card.keywords:
                            cards_to_die.append(card)
        
        for card in cards_to_die:
            owner = card.owner
            if owner:
                source_zone = owner.zones[ZoneType.BATTLEFIELD]
                dest_zone = owner.zones[ZoneType.GRAVEYARD]
                self.change_zone(card, source_zone, dest_zone)
                
        return len(cards_to_die) > 0
