export const achievementCategories = [
  "Daily & Routine", "Skill & Mastery", "Career & Boss Battles",
  "Health & Mind", "Exploration & Secrets",
] as const;
export const tiers = ["Common", "Rare", "Epic", "Legendary"] as const;
export const questKinds = ["side", "main", "boss"] as const;

export type EarnedAchievement = {
  id: string;
  title: string;
  icon: string;
  xp: number;
};

export function earnedAchievementTitles(achievements: EarnedAchievement[]) {
  return achievements.map((achievement) => achievement.title).join(", ");
}

export type Achievement = {
  id: string;
  title: string;
  description: string;
  category: string;
  tier: string;
  xp: number;
  awardedXp: number;
  target: number;
  current: number;
  icon: string;
  tracking: string;
  taskId: string | null;
  milestoneInterval: number | null;
  bestStreak: number;
  lastCompletedDay: string | null;
  reward: string;
  earnedAt: string | null;
};

export type Quest = {
  id: string;
  title: string;
  description: string;
  kind: string;
  tier: string;
  points: number;
  completedAt: string | null;
  templateId: string | null;
};

export type QuestTemplate = {
  id: string;
  track: string;
  kind: string;
  title: string;
  description: string;
  tier: string;
  points: number;
  position: number;
};
