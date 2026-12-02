// Copyright (c) 2026 The MVC developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#define BOOST_TEST_MODULE MVC_Test_Suite

#include "test/test_mvc.h"

#include "chainparams.h"
#include "key.h"
#include "random.h"

#include <boost/test/unit_test.hpp>
#include <stdexcept>

BasicTestingSetup::BasicTestingSetup(const std::string &chainName)
    : testConfig(GlobalConfig::GetModifiableGlobalConfig()) {
    RandomInit();
    if (!ECC_InitSanityCheck()) {
        throw std::runtime_error("ECC sanity check failed");
    }

    SelectParams(chainName);
    testConfig.Reset();
    testConfig.SetDefaultBlockSizeParams(Params().GetDefaultBlockSizeParams());
}

BasicTestingSetup::~BasicTestingSetup() {
    testConfig.Reset();
}
