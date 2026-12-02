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
#include "clientversion.h"
#include "dirty_block_index_store.h"
#include "disk_block_index.h"
#include "streams.h"
#include "validation.h"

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

BOOST_FIXTURE_TEST_CASE(mainnet_economic_defaults_match_chaininitparam, BasicTestingSetup) {
    const auto params = CreateChainParams(CBaseChainParams::MAIN);
    const auto& economic = params->EconomicParams();
    BOOST_CHECK_EQUAL(economic.firstBlockReward, 1365000000000000ULL);
    BOOST_CHECK_EQUAL(economic.initialReward, 2500000000ULL);
    BOOST_CHECK_EQUAL(economic.subsidyHalvingInterval, 147000);
    BOOST_CHECK_EQUAL(economic.firstBlockGenesisLockScript,
                      "fbb4f97162e02d3be2c860c7f4df5d860030b07f");
    BOOST_CHECK_EQUAL(economic.genesisLockHeight, 10);
    const std::string encoded = EncodeBase64(
        "1365000000000000:2500000000:147000:fbb4f97162e02d3be2c860c7f4df5d860030b07f:10");
    BOOST_CHECK_EQUAL(encoded,
        "MTM2NTAwMDAwMDAwMDAwMDoyNTAwMDAwMDAwOjE0NzAwMDpmYmI0Zjk3MTYyZTAyZDNiZTJjODYwYzdmNGRmNWQ4NjAwMzBiMDdmOjEw");
    BOOST_CHECK_EQUAL(EconomicParamsMismatchField(economic, economic), "");

    ChainEconomicParams mismatched { economic };
    mismatched.subsidyHalvingInterval = 210000;
    BOOST_CHECK_EQUAL(EconomicParamsMismatchField(mismatched, economic),
                      "subsidyHalvingInterval");
    mismatched = economic;
    mismatched.firstBlockReward = 1;
    BOOST_CHECK_EQUAL(EconomicParamsMismatchField(mismatched, economic),
                      "firstBlockReward");
}

BOOST_FIXTURE_TEST_CASE(block_index_uint64_tx_count_varint, BasicTestingSetup) {
    constexpr uint64_t largeCount { uint64_t{1} << 32 | 17 };
    constexpr uint64_t smallCount { 12345 };

    CBlockHeader header;
    CBlockIndex::TemporaryBlockIndex first { header };
    DirtyBlockIndexStore dirty;
    first.get()->SetDiskBlockData(largeCount, CDiskBlockPos{0, 0}, CDiskBlockMetaData{},
                                  CBlockSource::MakeUnknown(), dirty);
    CDataStream stream { SER_DISK, CLIENT_VERSION };
    CDiskBlockIndex diskFirst { *first.get() };
    stream << diskFirst;

    CBlockIndex::TemporaryBlockIndex second { header };
    CDiskBlockIndex diskSecond { *second.get() };
    stream >> diskSecond;
    BOOST_CHECK_EQUAL(second.get()->GetBlockTxCount(), largeCount);

    CDataStream small64 { SER_DISK, CLIENT_VERSION };
    CDataStream small32 { SER_DISK, CLIENT_VERSION };
    uint64_t smallAs64 { smallCount };
    uint32_t smallAs32 { smallCount };
    small64 << VARINT(smallAs64);
    small32 << VARINT(smallAs32);
    BOOST_CHECK_EQUAL(HexStr(small64), HexStr(small32));
}

BOOST_FIXTURE_TEST_CASE(guess_verification_progress_uint64_counts, BasicTestingSetup) {
    constexpr uint64_t largeCount { uint64_t{1} << 33 };
    CBlockHeader header;
    CBlockIndex::TemporaryBlockIndex index { header };
    index.get()->SetChainTxAndSequenceId(largeCount, 1);
    const double progress { GuessVerificationProgress(ChainTxData{0, 0, 0}, index.get()) };
    BOOST_CHECK_CLOSE(progress, 1.0, 0.0001);
}

BOOST_AUTO_TEST_SUITE_END()
