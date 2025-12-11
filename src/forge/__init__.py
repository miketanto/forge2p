from gymnasium.envs.registration import register

register(
    id='Forge-v0',
    entry_point='forge.gym.env:ForgeEnv',
)