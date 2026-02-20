#!/bin/bash
# Setup script for parallel worktree development
# Run from the main repo: cd ~/forge/forge-game && bash .forge-scrum/setup-worktrees.sh

set -e

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PARENT_DIR="$(dirname "$REPO_DIR")"

echo "=== Forge-Game Worktree Setup ==="
echo "Repo: $REPO_DIR"
echo "Worktrees will be created in: $PARENT_DIR"
echo ""

cd "$REPO_DIR"

# Create branches for Sprint 1
echo "Creating Sprint 1 branches..."
git branch w1/sprint-1/combat-keywords 2>/dev/null || echo "Branch w1/sprint-1/combat-keywords already exists"
git branch w2/sprint-1/noncombat-keywords 2>/dev/null || echo "Branch w2/sprint-1/noncombat-keywords already exists"
git branch w3/sprint-1/enchantments-artifacts 2>/dev/null || echo "Branch w3/sprint-1/enchantments-artifacts already exists"
git branch w4/sprint-1/effects-tokens 2>/dev/null || echo "Branch w4/sprint-1/effects-tokens already exists"

# Create worktrees
echo ""
echo "Creating worktrees..."

for i in 1 2 3 4; do
    WT_DIR="$PARENT_DIR/forge-game-w${i}"
    case $i in
        1) BRANCH="w1/sprint-1/combat-keywords" ;;
        2) BRANCH="w2/sprint-1/noncombat-keywords" ;;
        3) BRANCH="w3/sprint-1/enchantments-artifacts" ;;
        4) BRANCH="w4/sprint-1/effects-tokens" ;;
    esac

    if [ -d "$WT_DIR" ]; then
        echo "  Worktree $WT_DIR already exists, skipping"
    else
        git worktree add "$WT_DIR" "$BRANCH"
        echo "  Created: $WT_DIR -> $BRANCH"
    fi
done

echo ""
echo "=== Setup Complete ==="
echo ""
echo "Worktree locations:"
git worktree list
echo ""
echo "Next steps:"
echo "  1. Open 4 terminal tabs"
echo "  2. In each tab, cd to the corresponding worktree:"
echo "     Tab 1: cd $PARENT_DIR/forge-game-w1"
echo "     Tab 2: cd $PARENT_DIR/forge-game-w2"
echo "     Tab 3: cd $PARENT_DIR/forge-game-w3"
echo "     Tab 4: cd $PARENT_DIR/forge-game-w4"
echo "  3. Run 'claude' in each tab"
echo "  4. Tell each: 'you are W1', 'you are W2', etc."
echo ""
echo "PM stays in: $REPO_DIR (master branch)"
