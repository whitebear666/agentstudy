/*
 * Resolve account-owned profile state after the authenticated profile request.
 * Related module: main.jsx applies the returned state to the React account UI.
 */
export function resolveAccountProfile(profile, legacyImported, initialTasteProfile) {
  if (Object.keys(profile).length > 0) {
    return {
      account: profile.account || {},
      tasteProfile: { ...initialTasteProfile, ...(profile.tasteProfile || {}) },
      favoriteRecipes: profile.favoriteRecipes || [],
      blacklistedRecipes: profile.blacklistedRecipes || [],
      recentEaten: profile.recentEaten || [],
      feedbackAvoidRecipes: profile.feedbackAvoidRecipes || [],
      dishFeedback: profile.dishFeedback || [],
      menuHistory: profile.menuHistory || [],
      favoriteMenus: profile.favoriteMenus || [],
    };
  }

  if (!legacyImported) return null;

  return {
    account: {},
    tasteProfile: initialTasteProfile,
    favoriteRecipes: [],
    blacklistedRecipes: [],
    recentEaten: [],
    feedbackAvoidRecipes: [],
    dishFeedback: [],
    menuHistory: [],
    favoriteMenus: [],
  };
}
