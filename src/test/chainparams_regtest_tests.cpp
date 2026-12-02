// Copyright (c) 2026 The MVC developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#include "test/test_mvc.h"

#include "arith_uint256.h"
#include "block_index.h"
#include "chainparams.h"
#include "config.h"
#include "pow.h"
#include "primitives/block.h"
#include "uint256.h"

#include <boost/test/unit_test.hpp>

BOOST_AUTO_TEST_SUITE(chainparams_regtest_tests)

BOOST_FIXTURE_TEST_CASE(regtest_genesis_and_network_constants, BasicTestingSetup) {
    const auto params = CreateChainParams(CBaseChainParams::REGTEST);

    BOOST_CHECK_EQUAL(params->NetworkIDString(), "regtest");
    BOOST_CHECK_EQUAL(params->GetDefaultPort(), 18444);
    BOOST_CHECK_EQUAL(params->GetConsensus().hashGenesisBlock.GetHex(),
                      "7ef7e4589c8cfd612b2e86158fd8227258c92770381c875a6cb656e735aec0ab");
    BOOST_CHECK_EQUAL(params->GenesisBlock().hashMerkleRoot.GetHex(),
                      "921c9ad4264610101e46b4e67b7c030fbcc4ca9633bbd40b3079a62cf3ef531d");
    BOOST_CHECK_EQUAL(params->GenesisBlock().nNonce, 0);
    BOOST_CHECK_EQUAL(params->GenesisBlock().nBits, 0x207fffff);
    BOOST_CHECK(params->GetConsensus().fPowNoRetargeting);
    BOOST_CHECK(params->GetConsensus().fPowAllowMinDifficultyBlocks);
    BOOST_CHECK_EQUAL(params->GetConsensus().strictTxVersionHeight, 1);
}

BOOST_FIXTURE_TEST_CASE(main_and_testnet_consensus_unchanged, BasicTestingSetup) {
    const auto mainParams = CreateChainParams(CBaseChainParams::MAIN);
    const auto testParams = CreateChainParams(CBaseChainParams::TESTNET);

    BOOST_CHECK(!mainParams->GetConsensus().fPowNoRetargeting);
    BOOST_CHECK(!testParams->GetConsensus().fPowNoRetargeting);
    BOOST_CHECK_EQUAL(mainParams->GetConsensus().hashGenesisBlock.GetHex(),
                      "000000000000000001d956714215d96ffc00e0afda4cd0a96c96f8d802b1662b");
    BOOST_CHECK_EQUAL(testParams->GetConsensus().hashGenesisBlock.GetHex(),
                      "000000005abc148d1e91534997189fcce59056c980a7164e8eca2e2ce29a1575");
    BOOST_CHECK_EQUAL(mainParams->GetConsensus().powLimit.GetHex(),
                      "00000000ffffffffffffffffffffffffffffffffffffffffffffffffffffffff");
    BOOST_CHECK_EQUAL(testParams->GetConsensus().powLimit.GetHex(),
                      "00000000ffffffffffffffffffffffffffffffffffffffffffffffffffffffff");
}

BOOST_FIXTURE_TEST_CASE(regtest_next_work_never_retargets, BasicTestingSetup) {
    DummyConfig config(CBaseChainParams::REGTEST);

    CBlockHeader header;
    BOOST_CHECK_EQUAL(GetNextWorkRequired(nullptr, &header, config),
                      UintToArith256(config.GetChainParams().GetConsensus().powLimit).GetCompact());

    CBlockHeader prevHeader;
    prevHeader.nBits = 0x207fffff;
    CBlockIndex::TemporaryBlockIndex prevIndex(prevHeader);
    prevIndex->SetBits(0x1d00ffff);

    BOOST_CHECK_EQUAL(GetNextWorkRequired(prevIndex.get(), &header, config), 0x1d00ffff);
}

BOOST_AUTO_TEST_SUITE_END()
