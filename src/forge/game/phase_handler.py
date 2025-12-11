from forge.game.enums import PhaseType

class PhaseHandler:
    def __init__(self, game):
        self.game = game
        self.current_phase = PhaseType.UNTAP
        self.turn_count = 1
        self.active_player_index = 0
        self.priority_player_index = 0
        self.priority_passed_count = 0
        self.ordered_phases = [
            PhaseType.UNTAP,
            PhaseType.UPKEEP,
            PhaseType.DRAW,
            PhaseType.MAIN1,
            PhaseType.COMBAT_BEGIN,
            PhaseType.COMBAT_DECLARE_ATTACKERS,
            PhaseType.COMBAT_DECLARE_BLOCKERS,
            PhaseType.COMBAT_DAMAGE,
            PhaseType.COMBAT_END,
            PhaseType.MAIN2,
            PhaseType.END_OF_TURN,
            PhaseType.CLEANUP
        ]

    def next_phase(self):
        current_index = self.ordered_phases.index(self.current_phase)
        if current_index < len(self.ordered_phases) - 1:
            self.current_phase = self.ordered_phases[current_index + 1]
        else:
            # End of turn, loop back to start and switch player
            self.current_phase = self.ordered_phases[0]
            self.turn_count += 1
            self.active_player_index = (self.active_player_index + 1) % len(self.game.players)
        
        self.priority_player_index = self.active_player_index
        self.perform_turn_based_actions()

    def pass_priority(self):
        self.priority_passed_count += 1
        if self.priority_passed_count >= len(self.game.players):
            # All players passed
            if self.game.stack:
                self.game.resolve_stack()
                # After resolution, active player gets priority again
                self.priority_player_index = self.active_player_index
                self.priority_passed_count = 0
            else:
                # Stack empty, move to next phase
                self.next_phase()
                self.priority_passed_count = 0
        else:
            # Pass to next player
            self.priority_player_index = (self.priority_player_index + 1) % len(self.game.players)

    def perform_turn_based_actions(self):
        if self.current_phase == PhaseType.UNTAP:
            # Untap all permanents for active player
            # TODO: Implement untap logic when permanents are ready
            pass
        elif self.current_phase == PhaseType.DRAW:
            # Active player draws a card
            if self.game.players:
                active_player = self.game.players[self.active_player_index]
                active_player.draw_card()
        elif self.current_phase == PhaseType.COMBAT_BEGIN:
            self.game.combat.reset()
        elif self.current_phase == PhaseType.COMBAT_DAMAGE:
            self.resolve_combat_damage()
        elif self.current_phase == PhaseType.COMBAT_END:
            self.game.combat.reset()
        elif self.current_phase == PhaseType.CLEANUP:
            # Remove all damage from permanents
            for player in self.game.players:
                # Assuming we only check battlefield for damage
                # We need to import ZoneType here or use string if possible, but better to import
                # Since we can't easily add import at top with replace_string, we'll assume ZoneType is available or use hardcoded access if needed.
                # But wait, I can't easily iterate zones without ZoneType enum.
                # Let's try to access zones by iterating values if possible, or just assume BATTLEFIELD is present.
                # Actually, let's just iterate all cards in all zones? No, only battlefield matters for damage.
                # I'll add the import in a separate edit or use `player.zones` values.
                for zone in player.zones.values():
                    for card in zone.cards:
                        card.damage = 0
                        card.received_deathtouch_damage = False

    def resolve_combat_damage(self):
        combat = self.game.combat
        for attacker in combat.attackers:
            blockers = combat.blockers.get(attacker, [])
            if not blockers:
                # Unblocked - damage to player
                defending_player = self.game.get_defending_player(self.active_player_index)
                defending_player.life -= attacker.power
            else:
                # Blocked - damage to blockers
                # Use damage assignment order
                ordered_blockers = combat.damage_assignment_order.get(attacker, blockers)
                remaining_damage = attacker.power
                
                for blocker in ordered_blockers:
                    if remaining_damage <= 0:
                        break
                        
                    # Calculate lethal damage
                    lethal_amount = max(0, blocker.toughness - blocker.damage)
                    
                    if "Deathtouch" in attacker.keywords:
                        lethal_amount = 1
                        
                    damage_to_assign = min(remaining_damage, lethal_amount)
                    
                    # If we have excess damage, we can assign more to this blocker or move to next.
                    # Default behavior: assign lethal and move on.
                    # If it's the last blocker, assign all remaining.
                    if blocker == ordered_blockers[-1]:
                        damage_to_assign = remaining_damage
                    
                    blocker.damage += damage_to_assign
                    if "Deathtouch" in attacker.keywords and damage_to_assign > 0:
                        blocker.received_deathtouch_damage = True
                        
                    remaining_damage -= damage_to_assign
                    
                # Blockers deal damage to attacker
                for blocker in blockers:
                    attacker.damage += blocker.power
