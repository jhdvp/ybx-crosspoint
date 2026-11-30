#include <ComplexShaper.h>
#include <HalMemory.h>
#include <Memory.h>
#include <gtest/gtest.h>

class ComplexShaperPsramAdmissionTest : public testing::Test {
 protected:
  void SetUp() override {
    ComplexShaper::releaseAll();
    ComplexShaper::setMemoryBudget(1024 * 1024);
    HalMemory::psram = {};
    HalMemory::internal = {};
    ESP.maxAllocBytes = UINT32_MAX;
  }

  void TearDown() override {
    ComplexShaper::releaseAll();
    HalMemory::psram = {};
    HalMemory::internal = {};
    ESP.maxAllocBytes = UINT32_MAX;
  }
};

TEST_F(ComplexShaperPsramAdmissionTest, RefusesWhenPsramHeadroomIsMissing) {
  HalMemory::psram.freeBytes = 512 * 1024 - 1;
  EXPECT_EQ(ComplexShaper::allocate(1024), nullptr);
}

TEST_F(ComplexShaperPsramAdmissionTest, RefusesWhenPsramLargestBlockIsTooSmall) {
  HalMemory::psram.largestBlockBytes = 1024;
  EXPECT_EQ(ComplexShaper::allocate(1024), nullptr);
}

TEST_F(ComplexShaperPsramAdmissionTest, RefusesWhenInternalHeadroomIsMissing) {
  HalMemory::internal.freeBytes = 32 * 1024 - 1;
  EXPECT_EQ(ComplexShaper::allocate(1024), nullptr);
}

TEST_F(ComplexShaperPsramAdmissionTest, AdmitsWhenBothReservesRemain) {
  void* memory = ComplexShaper::allocate(1024);
  ASSERT_NE(memory, nullptr);
  ComplexShaper::deallocate(memory);
}

TEST_F(ComplexShaperPsramAdmissionTest, LargeContiguousBlockMayUsePsram) {
  ESP.maxAllocBytes = 1024;
  HalMemory::psram.largestBlockBytes = 8192;
  EXPECT_TRUE(hasContiguousHeap(5000));
}

TEST_F(ComplexShaperPsramAdmissionTest, LargeContiguousBlockMayFallBackToInternal) {
  ESP.maxAllocBytes = 8192;
  HalMemory::psram.largestBlockBytes = 1024;
  EXPECT_TRUE(hasContiguousHeap(5000));
}

TEST_F(ComplexShaperPsramAdmissionTest, LargeContiguousBlockFailsWhenNeitherDomainFits) {
  ESP.maxAllocBytes = 1024;
  HalMemory::psram.largestBlockBytes = 1024;
  EXPECT_FALSE(hasContiguousHeap(5000));
}
