// Copyright (c) 2026 The MVC developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.
//
// Mainnet release parameters, on-disk transaction-count encoding, and client version.

#include "test/test_mvc.h"
#include "chainparams.h"
#include "chainparamsbase.h"
#include "clientversion.h"
#include "config.h"
#include "serialize.h"
#include "streams.h"
#include <boost/test/unit_test.hpp>
#include <cstdint>
#include <map>
#include <stdexcept>
#include <string>

BOOST_AUTO_TEST_SUITE(chainparams_release_values_tests)

BOOST_AUTO_TEST_CASE(mainnet_parameters_match_release_values) {
    SelectParams(CBaseChainParams::MAIN);
    const CChainParams &params = Params();
    const Consensus::Params &consensus = params.GetConsensus();
    const ChainEconomicParams &economic = params.EconomicParams();

    BOOST_CHECK_EQUAL(consensus.strictTxVersionHeight, 205344);
    BOOST_CHECK_EQUAL(consensus.genesisHeight, 1);
    BOOST_CHECK_EQUAL(consensus.defaultAssumeValid.GetHex(),
                      "00000000000000715afa1078240bde61750c0cfda1508dcb4b11d53c46a46083");
    BOOST_CHECK_EQUAL(consensus.nMinimumChainWork.GetHex(),
                      "000000000000000000000000000000000000000000149855a6f814497d05a0eb");
    // the assumevalid block must be below the activation height: otherwise
    // script checks (and with them the signature binding of legacy inputs)
    // would be skipped for blocks the strict rules apply to
    // (heights are not stored next to the hash; the checkpoint at 201000 below
    // pins the assumevalid block, and 201000 < 205344)

    BOOST_CHECK_EQUAL(economic.firstBlockReward, 1365000000000000ULL);
    BOOST_CHECK_EQUAL(economic.initialReward, 2500000000ULL);
    BOOST_CHECK_EQUAL(economic.subsidyHalvingInterval, 147000);
    BOOST_CHECK_EQUAL(economic.firstBlockGenesisLockScript, "fbb4f97162e02d3be2c860c7f4df5d860030b07f");
    BOOST_CHECK_EQUAL(economic.genesisLockHeight, 10);

    BOOST_CHECK_EQUAL(params.TxData().nTxCount, 570026017ULL);
    BOOST_CHECK_EQUAL(params.TxData().nTime, 1796105768);
    // 47.242.24.63:9883 and 47.239.239.128:9883, IPv4-mapped
    const auto &seeds = params.FixedSeeds();
    BOOST_REQUIRE_EQUAL(seeds.size(), 2U);
    const uint8_t expectedSeeds[2][4] = {{47, 242, 24, 63}, {47, 239, 239, 128}};
    for (size_t i = 0; i < seeds.size(); ++i) {
        BOOST_CHECK_EQUAL(seeds[i].port, 9883);
        BOOST_CHECK(seeds[i].addr[10] == 0xff && seeds[i].addr[11] == 0xff);
        BOOST_CHECK_EQUAL(std::memcmp(seeds[i].addr + 12, expectedSeeds[i], 4), 0);
    }
    // the mainnet checkpoint list keeps the 18 blocks that v0.2.1 had and
    // adds 4 (100000, 145000, 180000, 201000)
    BOOST_CHECK(params.Checkpoints().mapCheckpoints.count(0) == 1);
    BOOST_CHECK(params.Checkpoints().mapCheckpoints.count(21256) == 1);
    BOOST_CHECK(params.Checkpoints().mapCheckpoints.count(63000) == 1);
    BOOST_CHECK_EQUAL(params.Checkpoints().mapCheckpoints.size(), 22U);
    BOOST_CHECK(!params.MineBlocksOnDemand());
    BOOST_CHECK(!consensus.fPowNoRetargeting);

    const auto &checkpoints = params.Checkpoints().mapCheckpoints;
    const std::map<int32_t, std::string> expected = {
        {100000, "000000000000000001630ce7a1c6e7554ca22aaf03de011e1e4f21891638b5bc"},
        {145000, "000000000000000213befb4bfb7d8c8404f722a903fc076084b9b8c57d2c63dc"},
        {180000, "000000000000001108724e7af733da98160989489053e34bbac26b9b06c590a1"},
        {201000, "00000000000000715afa1078240bde61750c0cfda1508dcb4b11d53c46a46083"},
    };
    for (const auto &entry : expected) {
        const auto it = checkpoints.find(entry.first);
        BOOST_CHECK_MESSAGE(it != checkpoints.end() && it->second.GetHex() == entry.second, entry.first);
    }
    BOOST_CHECK_MESSAGE(checkpoints.rbegin()->first == 201000, checkpoints.rbegin()->first);

    SelectParams(CBaseChainParams::TESTNET);
    BOOST_CHECK_EQUAL(Params().GetConsensus().strictTxVersionHeight, 1);
    BOOST_CHECK(Params().GetConsensus().defaultAssumeValid.IsNull());
    BOOST_CHECK(!Params().MineBlocksOnDemand());
    BOOST_CHECK_EQUAL(Params().FixedSeeds().size(), 1U);

    SelectParams(CBaseChainParams::REGTEST);
    BOOST_CHECK_EQUAL(Params().GetConsensus().strictTxVersionHeight, 1);
    BOOST_CHECK(Params().MineBlocksOnDemand());
}

// nTx / nChainTx became 64-bit; the on-disk VARINT encoding of every value
// below 2^32 is byte-for-byte what v0.2.1 reads and writes.
BOOST_AUTO_TEST_CASE(disk_varint_encoding_is_unchanged) {
    for (uint64_t v : {uint64_t(0), uint64_t(1), uint64_t(253), uint64_t(300), uint64_t(65535),
                       uint64_t(65536), uint64_t(570026017), uint64_t(0xffffffffULL)}) {
        CDataStream as64(SER_DISK, CLIENT_VERSION);
        CDataStream as32(SER_DISK, CLIENT_VERSION);
        WriteVarInt<CDataStream, uint64_t>(as64, v);
        WriteVarInt<CDataStream, unsigned int>(as32, static_cast<unsigned int>(v));
        BOOST_CHECK(as64.str() == as32.str());
        unsigned int back32 = ReadVarInt<CDataStream, unsigned int>(as64);
        BOOST_CHECK_EQUAL(back32, v);
        uint64_t back64 = ReadVarInt<CDataStream, uint64_t>(as32);
        BOOST_CHECK_EQUAL(back64, v);
    }
    // a value that no longer fits in 32 bits is readable as uint64 but makes
    // a 32-bit reader (v0.2.1) throw
    CDataStream big(SER_DISK, CLIENT_VERSION);
    WriteVarInt<CDataStream, uint64_t>(big, uint64_t(0x100000000ULL));
    uint64_t back64 = ReadVarInt<CDataStream, uint64_t>(big);
    BOOST_CHECK_EQUAL(back64, 0x100000000ULL);
    CDataStream big32(SER_DISK, CLIENT_VERSION);
    WriteVarInt<CDataStream, uint64_t>(big32, uint64_t(0x100000000ULL));
    auto readAs32 = [](CDataStream &s) { return ReadVarInt<CDataStream, unsigned int>(s); };
    BOOST_CHECK_THROW(readAs32(big32), std::runtime_error);
}

BOOST_AUTO_TEST_CASE(client_version_is_unchanged) {
    BOOST_CHECK_EQUAL(CLIENT_VERSION, 100030000);
    BOOST_CHECK_EQUAL(CLIENT_VERSION_MAJOR, 0);
    BOOST_CHECK_EQUAL(CLIENT_VERSION_MINOR, 3);
    BOOST_CHECK_EQUAL(CLIENT_VERSION_REVISION, 0);
    BOOST_CHECK_EQUAL(CLIENT_VERSION_BUILD, 0);
    // v0.2.1.0 shipped the same integer: 100 * 1000000 + 2 * 10000 + 1 * 100
    BOOST_CHECK_EQUAL(100 * 1000000 + 2 * 10000 + 1 * 100, 100020100);
}

BOOST_AUTO_TEST_SUITE_END()
