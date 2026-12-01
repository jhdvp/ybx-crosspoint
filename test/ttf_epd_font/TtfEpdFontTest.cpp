#include <TtfEpdFont.h>
#include <gtest/gtest.h>

#include <cstdint>

namespace {

constexpr uint8_t kFontBytes[] = {0x00, 0x01, 0x00, 0x00, 0x02, 0x00, 0x03, 0x00};
TtfEpdFont* releaseDuringRasterize = nullptr;

class TtfEpdFontTest : public ::testing::Test {
 protected:
  void SetUp() override {
    freeink::font::FtFont::resetStats();
    releaseDuringRasterize = nullptr;
  }

  void TearDown() override {
    freeink::font::FtFont::resetStats();
    releaseDuringRasterize = nullptr;
  }

  void loadMaster(TtfEpdFont& master) {
    master.addResidentSource(TtfEpdFont::Regular, kFontBytes, sizeof(kFontBytes));
    ASSERT_TRUE(master.load(12));
  }
};

TEST_F(TtfEpdFontTest, MasterPlusVariantReleaseAndRefault) {
  TtfEpdFont master;
  loadMaster(master);
  TtfEpdFont variant;
  ASSERT_TRUE(variant.loadVariantOf(master, 14));

  ASSERT_TRUE(master.build("B", TtfEpdFont::Bold));
  ASSERT_TRUE(variant.build("B", TtfEpdFont::Bold));
  EXPECT_EQ(freeink::font::FtFont::initCalls, 2);

  variant.releaseResidentCaches();
  EXPECT_EQ(freeink::font::FtFont::deinitCalls, 0);
  master.releaseResidentCaches();
  EXPECT_EQ(freeink::font::FtFont::deinitCalls, 1);

  EXPECT_TRUE(variant.build("C", TtfEpdFont::Bold));
  EXPECT_TRUE(master.build("D", TtfEpdFont::Bold));
  EXPECT_EQ(freeink::font::FtFont::initCalls, 3);
  EXPECT_EQ(freeink::font::FtFont::deinitCalls, 1);
}

TEST_F(TtfEpdFontTest, FailedReloadDoesNotReleaseBorrowedFace) {
  TtfEpdFont master;
  loadMaster(master);
  TtfEpdFont variant;
  ASSERT_TRUE(variant.loadVariantOf(master, 14));
  ASSERT_TRUE(master.build("B", TtfEpdFont::Bold));
  ASSERT_TRUE(variant.build("B", TtfEpdFont::Bold));

  // A variant has no sources: load() clears master_ before returning false, but
  // leaves f.ft pointing at the master's storage.
  ASSERT_FALSE(variant.load(18));
  variant.releaseResidentCaches();
  EXPECT_EQ(freeink::font::FtFont::deinitCalls, 0);

  EXPECT_TRUE(master.build("C", TtfEpdFont::Bold));
  EXPECT_EQ(freeink::font::FtFont::notReadyGlyphQueries, 0);
  master.releaseResidentCaches();
  EXPECT_EQ(freeink::font::FtFont::deinitCalls, 1);
}

TEST_F(TtfEpdFontTest, MasterReleaseHonorsVariantFaceLock) {
  TtfEpdFont master;
  loadMaster(master);
  TtfEpdFont variant;
  ASSERT_TRUE(variant.loadVariantOf(master, 14));
  ASSERT_TRUE(master.build("B", TtfEpdFont::Bold));

  releaseDuringRasterize = &master;
  freeink::font::FtFont::rasterizeHook = [] {
    TtfEpdFont* font = releaseDuringRasterize;
    releaseDuringRasterize = nullptr;
    if (font) font->releaseResidentCaches();
  };

  ASSERT_TRUE(variant.build("B", TtfEpdFont::Bold));
  EXPECT_EQ(freeink::font::FtFont::deinitCalls, 0);
  EXPECT_TRUE(master.build("C", TtfEpdFont::Bold));
  EXPECT_EQ(freeink::font::FtFont::initCalls, 2);
}

}  // namespace
