#include <gtest/gtest.h>

#include <utility>

#include <set>

#include "util/YbxHomeLayout.h"

namespace fui = freeink::ui;

namespace {
bool contains(fui::Rect outer, fui::Rect inner) {
  return inner.width > 0 && inner.height > 0 && inner.x >= outer.x && inner.y >= outer.y &&
         inner.right() <= outer.right() && inner.bottom() <= outer.bottom();
}
// A part the hero cannot hold is dropped instead of drawn, so only its
// position has to stay inside.
bool placed(fui::Rect outer, fui::Rect inner) {
  return contains(outer, inner) || (inner.empty() && inner.x >= outer.x && inner.y >= outer.y &&
                                    inner.right() <= outer.right());
}
bool overlaps(fui::Rect a, fui::Rect b) {
  return a.x < b.right() && a.right() > b.x && a.y < b.bottom() && a.bottom() > b.y;
}
}  // namespace

TEST(YbxHomeLayout, EveryActionFitsAllPanelRotationsAndSourceStates) {
  for (const auto panel : {fui::Size{480, 800}, fui::Size{528, 792}}) {
    for (int orientation = 0; orientation < 4; ++orientation) {
      const bool landscape = orientation % 2;
      const int w = landscape ? panel.height : panel.width;
      const int h = landscape ? panel.width : panel.height;
      // Home hints move to each physical edge as the panel rotates.
      const int x = orientation == 1 ? 40 : 0;
      const int y = orientation == 2 ? 40 : 0;
      const fui::Rect safe{static_cast<int16_t>(20 + x), static_cast<int16_t>(y),
                           static_cast<int16_t>(w - 40 - (landscape ? 40 : 0)),
                           static_cast<int16_t>(h - (landscape ? 0 : 40))};
      for (bool catalogs : {false, true}) {
        for (bool recent : {false, true}) {
          for (int body : {24, 28, 32}) {
            const auto ui = ybxhome::layout(safe, body, 24, catalogs, recent);
            ASSERT_TRUE(contains(safe, ui.header));
            ASSERT_TRUE(contains(safe, ui.hero));
            EXPECT_FALSE(overlaps(ui.header, ui.hero));
            ASSERT_TRUE(contains(safe, ui.statistics));
            EXPECT_FALSE(overlaps(ui.hero, ui.statistics));
            if (recent) EXPECT_FALSE(overlaps(ui.statistics, ui.recent));
            // Hero has room for label, two title lines, author and progress.
            EXPECT_GE(ui.hero.height, 24 + 6 + 2 * body + 24 + 24 + 20);
            for (int i = 0; i < ui.actionCount; ++i) {
              ASSERT_TRUE(contains(safe, ui.actions[i]));
              EXPECT_FALSE(overlaps(ui.hero, ui.actions[i]));
              EXPECT_FALSE(overlaps(ui.statistics, ui.actions[i]));
              for (int j = i + 1; j < ui.actionCount; ++j) EXPECT_FALSE(overlaps(ui.actions[i], ui.actions[j]));
              if (recent) EXPECT_FALSE(overlaps(ui.recent, ui.actions[i]));
            }
            if (recent) {
              ASSERT_TRUE(contains(safe, ui.recent));
              EXPECT_FALSE(overlaps(ui.hero, ui.recent));
              // Two recent slots retain a cover plus two small title lines.
              EXPECT_GE(ui.recent.height, 3 * 24 + 30);
            }
          }
        }
      }
    }
  }
}

TEST(YbxHomeNavigation, AllBooksAndLegacyActionsAreReachableExactlyOnce) {
  for (int books = 0; books <= ybxhome::MAX_BOOKS; ++books) {
    for (bool catalogs : {false, true}) {
      const int count = ybxhome::visibleCount(books, catalogs, false);
      const int first = ybxhome::actionForPosition(books, catalogs, 0, false);
      int current = first;
      std::set<int> visited;
      for (int i = 0; i < count; ++i) {
        EXPECT_TRUE(visited.insert(current).second);
        const int next = ybxhome::moveSelection(current, books, catalogs, false, 1);
        EXPECT_EQ(ybxhome::moveSelection(next, books, catalogs, false, -1), current);
        current = next;
      }
      EXPECT_EQ(current, first);
      EXPECT_EQ(visited.count(ybxhome::statisticsAction(books, catalogs)), 1u);
      for (int i = 0; i < 3; ++i) EXPECT_TRUE(visited.insert(ybxhome::moreChoiceAction(books, catalogs, i)).second);
      for (int id = 0; id <= ybxhome::moreAction(books, catalogs); ++id) EXPECT_EQ(visited.count(id), 1u);
      for (int i = 0; i < 3; ++i)
        EXPECT_EQ(ybxhome::visibleSelection(ybxhome::moreChoiceAction(books, catalogs, i), books, catalogs, false),
                  ybxhome::moreAction(books, catalogs));
      EXPECT_EQ(ybxhome::moveSelection(-1, books, catalogs, false, 1), first);
      EXPECT_EQ(ybxhome::actionForPosition(books, catalogs, count, false), -1);
      // The card is only in the ring while it is on screen.
      EXPECT_EQ(visited.count(ybxhome::onboardingAction), 0u);
      EXPECT_EQ(ybxhome::visibleSelection(ybxhome::onboardingAction, books, catalogs, false),
                ybxhome::moreAction(books, catalogs));
    }
  }
}

TEST(YbxHomeNavigation, PairingCardJoinsTheRingWithoutLosingAnyAction) {
  // The card only replaces an empty hero, so books is always 0 here; the wider
  // matrix keeps the mapping honest if that ever changes.
  for (int books = 0; books <= ybxhome::MAX_BOOKS; ++books) {
    for (bool catalogs : {false, true}) {
      const int count = ybxhome::visibleCount(books, catalogs, true);
      EXPECT_EQ(count, ybxhome::visibleCount(books, catalogs, false) + 1);
      std::set<int> plain;
      for (int pos = 0; pos < ybxhome::visibleCount(books, catalogs, false); ++pos)
        plain.insert(ybxhome::actionForPosition(books, catalogs, pos, false));
      const int first = ybxhome::actionForPosition(books, catalogs, 0, true);
      EXPECT_EQ(first, ybxhome::actionForPosition(books, catalogs, 0, false));
      int current = first;
      std::set<int> withCard;
      for (int i = 0; i < count; ++i) {
        EXPECT_TRUE(withCard.insert(current).second);
        const int next = ybxhome::moveSelection(current, books, catalogs, true, 1);
        EXPECT_EQ(ybxhome::moveSelection(next, books, catalogs, true, -1), current);
        current = next;
      }
      EXPECT_EQ(current, first);
      EXPECT_EQ(withCard.count(ybxhome::onboardingAction), 1u);
      withCard.erase(ybxhome::onboardingAction);
      // Exactly one action was added: the ordinary ring survives intact.
      EXPECT_EQ(plain, withCard);
      EXPECT_EQ(ybxhome::visibleSelection(ybxhome::onboardingAction, books, catalogs, true),
                ybxhome::onboardingAction);
      EXPECT_EQ(ybxhome::moveSelection(-1, books, catalogs, true, 1), first);
      EXPECT_EQ(ybxhome::actionForPosition(books, catalogs, count, true), -1);
    }
  }
}

TEST(YbxOnboardingDecision, CardReplacesOnlyAnEmptyUnlinkedHome) {
  EXPECT_TRUE(ybxhome::needsOnboarding(false, false));
  EXPECT_FALSE(ybxhome::needsOnboarding(true, false));
  EXPECT_FALSE(ybxhome::needsOnboarding(false, true));
  EXPECT_FALSE(ybxhome::needsOnboarding(true, true));
}

TEST(YbxOnboardingCard, AskStepsAndButtonFillTheHeroOfEveryHomeState) {
  for (const auto panel : {fui::Size{480, 800}, fui::Size{528, 792}}) {
    for (int orientation = 0; orientation < 4; ++orientation) {
      const bool landscape = orientation % 2;
      const int w = landscape ? panel.height : panel.width;
      const int h = landscape ? panel.width : panel.height;
      const int x = orientation == 1 ? 40 : 0;
      const int y = orientation == 2 ? 40 : 0;
      const fui::Rect safe{static_cast<int16_t>(20 + x), static_cast<int16_t>(y),
                           static_cast<int16_t>(w - 40 - (landscape ? 40 : 0)),
                           static_cast<int16_t>(h - (landscape ? 0 : 40))};
      for (bool catalogs : {false, true}) {
        // UI_10/UI_12 is the shipped tier; the larger pairs keep the promise for
        // any board whose UI font metrics come out taller.
        for (const auto lines : {std::pair{17, 14}, {24, 24}, {28, 24}, {32, 28}, {32, 32}}) {
          const int body = lines.first;
          const int small = lines.second;
          // An empty home never reserves the recent-book row.
          const auto ui = ybxhome::layout(safe, body, small, catalogs, false);
          const auto card = ybxhome::onboardingCard(ui.hero, body, small);
          ASSERT_TRUE(placed(ui.hero, card.ask));
          ASSERT_TRUE(placed(ui.hero, card.steps));
          ASSERT_TRUE(contains(ui.hero, card.button));
          EXPECT_FALSE(overlaps(card.ask, card.steps));
          EXPECT_FALSE(overlaps(card.steps, card.button));
          EXPECT_FALSE(overlaps(card.ask, card.button));
          EXPECT_EQ(card.steps.height % small, 0);
          EXPECT_GE(card.button.height, std::min(44, ui.hero.height - 2 * ybxhome::ONBOARDING_PADDING));
          EXPECT_GE(card.button.width, ui.hero.width - 2 * ybxhome::ONBOARDING_PADDING);
          EXPECT_GE(card.ask.width, 8 * small);
          if (ui.hero.height >= ybxhome::onboardingCardHeight(body, small)) {
            // Room for the whole card: nothing may be dropped.
            EXPECT_EQ(card.ask.height, ybxhome::ONBOARDING_ASK_LINES * body);
            EXPECT_EQ(card.steps.height, ybxhome::ONBOARDING_STEPS * small);
          } else if (card.ask.height < ybxhome::ONBOARDING_ASK_LINES * body) {
            // The ask loses a line only once every step line is gone.
            EXPECT_TRUE(card.steps.empty());
          }
        }
      }
    }
  }
}

TEST(YbxOnboardingCard, ShortHeroDropsStepLinesBeforeTheAskText) {
  const fui::Rect hero{10, 100, 200, 120};
  const auto card = ybxhome::onboardingCard(hero, 28, 24);
  EXPECT_LT(hero.height, ybxhome::onboardingCardHeight(28, 24));
  // One ask line plus one step line does not fit, so the steps go and the
  // question keeps its line above the button.
  EXPECT_EQ(card.ask.height, 28);
  EXPECT_TRUE(card.steps.empty());
  EXPECT_GE(card.button.height, 44);
  EXPECT_TRUE(contains(hero, card.ask));
  EXPECT_TRUE(contains(hero, card.button));
  EXPECT_LE(card.ask.bottom() + ybxhome::ONBOARDING_GAP, card.button.y);
  // A hero with room for the button alone still keeps it inside and tappable.
  const fui::Rect tiny{10, 100, 200, 60};
  const auto tight = ybxhome::onboardingCard(tiny, 28, 24);
  EXPECT_TRUE(tight.ask.empty());
  EXPECT_TRUE(tight.steps.empty());
  EXPECT_FALSE(tight.button.empty());
  EXPECT_TRUE(contains(tiny, tight.button));
}

TEST(YbxStatisticsLayout, AllPanelsAndTouchActionsFitEveryOrientation) {
  for (auto panel : {fui::Size{480, 800}, fui::Size{528, 792}}) {
    for (int orientation = 0; orientation < 4; ++orientation) {
      const int w = orientation % 2 ? panel.height : panel.width;
      const int h = orientation % 2 ? panel.width : panel.height;
      const fui::Rect safe{20, 8, static_cast<int16_t>(w - 40), static_cast<int16_t>(h - 16)};
      for (int line : {24, 29, 32}) {
        auto ui = ybxhome::statisticsLayout(safe, line);
        const std::array<fui::Rect, 7> parts{ui.title,      ui.panel,      ui.finished,  ui.status,
                                             ui.actions[0], ui.actions[1], ui.actions[2]};
        for (size_t i = 0; i < parts.size(); ++i) {
          EXPECT_TRUE(contains(safe, parts[i]));
          for (size_t j = i + 1; j < parts.size(); ++j) EXPECT_FALSE(overlaps(parts[i], parts[j]));
        }
        EXPECT_GE(ui.panel.height, 4 * line + 24);
        for (auto action : ui.actions) {
          EXPECT_GE(action.height, 44);
          EXPECT_GE(action.width, 44);
        }
      }
    }
  }
}

TEST(YbxReadingChart, ZeroAndUnknownDoNotBecomePositiveBars) {
  EXPECT_EQ(ybxhome::readingBarHeight(0, 100, 240), 0);
  EXPECT_EQ(ybxhome::readingBarHeight(-1, 100, 240), 0);
  EXPECT_EQ(ybxhome::readingBarHeight(1, 1000, 24), 1);
  EXPECT_EQ(ybxhome::readingBarHeight(100, 100, 240), 240);
  EXPECT_EQ(ybxhome::readingBarHeight(INT32_MAX, INT32_MAX, 240), 240);
}
