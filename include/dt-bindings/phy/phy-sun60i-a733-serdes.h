/* SPDX-License-Identifier: (GPL-2.0-only OR BSD-2-Clause) */
/*
 * Allwinner A733 SerDes subsystem specifiers.
 */
#ifndef _DT_BINDINGS_PHY_SUN60I_A733_SERDES_H_
#define _DT_BINDINGS_PHY_SUN60I_A733_SERDES_H_

/* #phy-cells = <1> */
#define SERDES_PHY_COMBO0_USB3		0
#define SERDES_PHY_COMBO1_PCIE		1

/* #clock-cells = <1>: bus gates of the USB 3.1 controller */
#define SERDES_CLK_USB3_HCLK		0
#define SERDES_CLK_USB3_ACLK		1

/* #reset-cells = <1> */
#define SERDES_RST_USB2_PHY		0

#endif /* _DT_BINDINGS_PHY_SUN60I_A733_SERDES_H_ */
