/* SPDX-License-Identifier: GPL-2.0-or-later */

#include "testing/testing.h"

#include "IMB_paint_deposition.hh"

namespace blender::imbuf::tests {

TEST(PaintDeposition, FlowAndOpacity)
{
  const PaintDeposition dab{0.25f, 0.8f, true, true, 0.0f, 0.0f, 0};
  EXPECT_FLOAT_EQ(dab.coverage(0, 0.5f), 65535.0f * 0.1f);
  EXPECT_FLOAT_EQ(dab.coverage(0, 1.0f), 13107.0f);
  EXPECT_FLOAT_EQ(dab.coverage(13107, 1.0f), 22937.25f);
  EXPECT_FLOAT_EQ(dab.coverage(13107, 0.0f), 13107.0f);
}

TEST(PaintDeposition, NoBuildUp)
{
  const PaintDeposition dab{0.25f, 0.8f, false, true, 0.0f, 0.0f, 0};
  EXPECT_FLOAT_EQ(dab.coverage(13107, 1.0f), 13107.0f);
  EXPECT_FLOAT_EQ(dab.coverage(13107, 0.5f), 13107.0f);
}

TEST(PaintDeposition, FallingPressurePreservesCoverage)
{
  const PaintDeposition dab{1.0f, 0.1f, true, true, 0.0f, 0.0f, 0};
  EXPECT_FLOAT_EQ(dab.coverage(32768, 1.0f), 32768.0f);
}

TEST(PaintDeposition, WetEdges)
{
  PaintDeposition dab{1.0f, 0.5f, true, true, 0.0f, 0.0f, 0};
  EXPECT_FLOAT_EQ(dab.pigment(0.2f), 0.2f);
  dab.wet_edges = 1.0f;
  EXPECT_FLOAT_EQ(dab.pigment(0.0f), 0.0f);
  EXPECT_FLOAT_EQ(dab.pigment(0.175f), 0.5f);
  EXPECT_NEAR(dab.pigment(0.5f), 0.15f, 1e-5f);
}

TEST(PaintDeposition, GrainContrast)
{
  PaintDeposition dab{1.0f, 1.0f, true, true, 1.0f, 0.2f, 1};
  const float plain = dab.grain(float3(3.0f, 5.0f, 0.0f));
  dab.grain_contrast = 1.0f;
  const float sharp = dab.grain(float3(3.0f, 5.0f, 0.0f));
  EXPECT_GT(std::abs(sharp - 0.5f), std::abs(plain - 0.5f));
}

}  // namespace blender::imbuf::tests
