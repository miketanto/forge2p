import gymnasium as gym
import forge
from forge.game.enums import ZoneType

def main():
    print("Initializing Environment...")
    env = gym.make('Forge-v0')
    obs, info = env.reset()
    
    print("\nInitial State:")
    print(f"Observation: {obs}")
    
    game = env.unwrapped.game
    print(f"\nGame Object: {game}")
    for i, player in enumerate(game.players):
        print(f"\nPlayer {i+1}: {player}")
        print(f"  Life: {player.life}")
        print(f"  Hand Size: {len(player.zones[ZoneType.HAND].cards)}")
        print(f"  Library Size: {len(player.zones[ZoneType.LIBRARY].cards)}")

    print("\nTaking Step (Action 0)...")
    obs, reward, terminated, truncated, info = env.step(0)
    
    print("\nNew State:")
    print(f"Observation: {obs}")
    print(f"Reward: {reward}")
    
    game = env.unwrapped.game
    for i, player in enumerate(game.players):
        print(f"\nPlayer {i+1}: {player}")
        print(f"  Life: {player.life}")

if __name__ == "__main__":
    main()
