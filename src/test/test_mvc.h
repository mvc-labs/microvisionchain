// Copyright (c) 2026 The MVC developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#ifndef MVC_TEST_TEST_MVC_H
#define MVC_TEST_TEST_MVC_H

#include "chainparamsbase.h"
#include "config.h"

#include <string>

struct BasicTestingSetup {
    ConfigInit &testConfig;

    explicit BasicTestingSetup(
        const std::string &chainName = CBaseChainParams::REGTEST);
    ~BasicTestingSetup();
};

#endif // MVC_TEST_TEST_MVC_H
