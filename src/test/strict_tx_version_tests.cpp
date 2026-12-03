// Copyright (c) 2026 The MVC developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#include "test/test_mvc.h"

#include "chainparamsbase.h"
#include "coins.h"
#include "config.h"
#include "consensus/validation.h"
#include "key.h"
#include "primitives/transaction.h"
#include "pubkey.h"
#include "script/interpreter.h"
#include "script/script.h"
#include "script/sighashtype.h"
#include "txdb.h"
#include "uint256.h"
#include "utilstrencodings.h"
#include "validation.h"

#include <boost/test/unit_test.hpp>
#include <cassert>
#include <climits>
#include <cstring>
#include <memory>
#include <string>
#include <vector>

namespace {

CScript MakeP2PKH(const CPubKey &pk) {
    CKeyID id = pk.GetID();
    CScript s;
    s << OP_DUP << OP_HASH160 << ToByteVector(id) << OP_EQUALVERIFY << OP_CHECKSIG;
    return s;
}

std::vector<uint8_t> MakeRealForkIdSig(const CKey &key, size_t targetLen = 71) {
    for (uint32_t nonce = 0; nonce < 10000; ++nonce) {
        uint256 hash;
        std::memset(hash.begin(), 0, 32);
        std::memcpy(hash.begin(), &nonce, sizeof(nonce));
        std::vector<uint8_t> sig;
        if (!key.Sign(hash, sig)) continue;
        sig.push_back(static_cast<uint8_t>(SIGHASH_ALL | SIGHASH_FORKID));
        if (sig.size() == targetLen) {
            return sig;
        }
    }
    assert(false && "Failed to generate signature of target length");
    return {};
}

std::vector<uint8_t> BuildDerSig(const std::vector<uint8_t> &r, const std::vector<uint8_t> &s, uint8_t hashType) {
    std::vector<uint8_t> out;
    out.push_back(0x30);
    out.push_back(static_cast<uint8_t>(2 + r.size() + 2 + s.size()));
    out.push_back(0x02);
    out.push_back(static_cast<uint8_t>(r.size()));
    out.insert(out.end(), r.begin(), r.end());
    out.push_back(0x02);
    out.push_back(static_cast<uint8_t>(s.size()));
    out.insert(out.end(), s.begin(), s.end());
    out.push_back(hashType);
    return out;
}

std::vector<uint8_t> MakeHighSForkIdSig() {
    std::vector<uint8_t> r(32, 0x11);
    std::vector<uint8_t> s = {
        0x00,
        0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF,
        0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFE,
        0xBA, 0xAE, 0xDC, 0xE6, 0xAF, 0x48, 0xA0, 0x3B,
        0xBF, 0xD2, 0x5E, 0x8C, 0xD0, 0x36, 0x41, 0x40
    };
    return BuildDerSig(r, s, static_cast<uint8_t>(SIGHASH_ALL | SIGHASH_FORKID));
}

std::vector<uint8_t> MakeShortValidDerSig63() {
    std::vector<uint8_t> r(28, 0x11);
    std::vector<uint8_t> s(28, 0x22);
    auto sig = BuildDerSig(r, s, static_cast<uint8_t>(SIGHASH_ALL | SIGHASH_FORKID));
    assert(sig.size() == 63);
    return sig;
}

CScript MakeNonMinimalPush(const std::vector<uint8_t> &data) {
    CScript s;
    s.push_back(OP_PUSHDATA1);
    s.push_back(static_cast<uint8_t>(data.size()));
    s.insert(s.end(), data.begin(), data.end());
    return s;
}

uint256 MakeTxId(uint8_t tag) {
    uint256 h;
    std::memset(h.begin(), tag, 32);
    return h;
}

struct StrictTxVersionFixture : BasicTestingSetup {
    CKey keyComp;
    CKey keyUncomp;
    CPubKey pubComp;
    CPubKey pubUncomp;
    std::vector<uint8_t> sig71Comp;
    std::vector<uint8_t> sig71Uncomp;
    std::vector<uint8_t> pkCompVec;
    std::vector<uint8_t> pkUncompVec;

    StrictTxVersionFixture() {
        uint8_t priv1[32];
        uint8_t priv2[32];
        for (int i = 0; i < 32; ++i) {
            priv1[i] = static_cast<uint8_t>(i + 1);
            priv2[i] = static_cast<uint8_t>(i + 33);
        }

        keyComp.Set(priv1, priv1 + 32, true);
        assert(keyComp.IsValid());
        pubComp = keyComp.GetPubKey();
        assert(pubComp.size() == 33);

        keyUncomp.Set(priv2, priv2 + 32, false);
        assert(keyUncomp.IsValid());
        pubUncomp = keyUncomp.GetPubKey();
        assert(pubUncomp.size() == 65);

        sig71Comp = MakeRealForkIdSig(keyComp, 71);
        sig71Uncomp = MakeRealForkIdSig(keyUncomp, 71);
        pkCompVec.assign(pubComp.begin(), pubComp.end());
        pkUncompVec.assign(pubUncomp.begin(), pubUncomp.end());
    }
};

struct StrictTxVersionCoinsFixture : StrictTxVersionFixture {
    CCoinsViewEmpty emptyView;
    CCoinsViewCache coins;
    CScript p2pkh1;
    CScript p2pkh2;
    CScript opTrue;
    CScript op2DropTrue;
    CScript opReturn;
    COutPoint outP2PKH1;
    COutPoint outP2PKH2;
    COutPoint outOpTrue;
    COutPoint outOp2DropTrue;
    CScript validScriptSig1;
    CScript validScriptSig2;

    StrictTxVersionCoinsFixture()
        : coins(emptyView),
          outP2PKH1(MakeTxId(0x01), 0),
          outP2PKH2(MakeTxId(0x02), 0),
          outOpTrue(MakeTxId(0x03), 0),
          outOp2DropTrue(MakeTxId(0x04), 0) {
        p2pkh1 = MakeP2PKH(pubComp);
        p2pkh2 = MakeP2PKH(pubUncomp);
        opTrue << OP_TRUE;
        op2DropTrue << OP_2DROP << OP_TRUE;
        opReturn << OP_FALSE << OP_RETURN << std::vector<uint8_t>{'h', 'i'};

        coins.AddCoin(outP2PKH1, CoinWithScript::MakeOwning(CTxOut(Amount(10000), p2pkh1), 10, false), true, 1);
        coins.AddCoin(outP2PKH2, CoinWithScript::MakeOwning(CTxOut(Amount(20000), p2pkh2), 10, false), true, 1);
        coins.AddCoin(outOpTrue, CoinWithScript::MakeOwning(CTxOut(Amount(30000), opTrue), 10, false), true, 1);
        coins.AddCoin(outOp2DropTrue, CoinWithScript::MakeOwning(CTxOut(Amount(40000), op2DropTrue), 10, false), true, 1);

        validScriptSig1 << sig71Comp << pkCompVec;
        validScriptSig2 << sig71Uncomp << pkUncompVec;
    }
};

} // namespace

BOOST_AUTO_TEST_SUITE(strict_tx_version_tests)

BOOST_FIXTURE_TEST_CASE(case01_p2pkh_shape, StrictTxVersionFixture) {
    CScript p2pkh = MakeP2PKH(pubComp);
    BOOST_REQUIRE_EQUAL(p2pkh.size(), 25);

    std::vector<uint8_t> len24(p2pkh.begin(), p2pkh.end() - 1);
    std::vector<uint8_t> len26(p2pkh.begin(), p2pkh.end());
    len26.push_back(OP_NOP);

    CScript p2sh;
    p2sh << OP_HASH160 << std::vector<uint8_t>(20, 0xaa) << OP_EQUAL;

    CScript opRet;
    opRet << OP_FALSE << OP_RETURN << std::vector<uint8_t>{0x01, 0x02, 0x03};

    CScript empty;

    BOOST_CHECK(IsP2PKH(p2pkh));
    BOOST_CHECK(!IsP2PKH(len24));
    BOOST_CHECK(!IsP2PKH(len26));
    BOOST_CHECK(!IsP2PKH(p2sh));
    BOOST_CHECK(!IsP2PKH(opRet));
    BOOST_CHECK(!IsP2PKH(empty));
}

BOOST_FIXTURE_TEST_CASE(case02_compressed_pubkey_scriptsig, StrictTxVersionFixture) {
    CScript ss;
    ss << sig71Comp << pkCompVec;
    BOOST_CHECK(IsStrictLegacyP2PKHScriptSig(ss));
}

BOOST_FIXTURE_TEST_CASE(case03_uncompressed_pubkey_scriptsig, StrictTxVersionFixture) {
    CScript ss;
    ss << sig71Uncomp << pkUncompVec;
    BOOST_CHECK(IsStrictLegacyP2PKHScriptSig(ss));
}

BOOST_FIXTURE_TEST_CASE(case04_rejects_leading_extra_pushes, StrictTxVersionFixture) {
    CScript ss;
    ss << std::vector<uint8_t>(36, 0x41)
       << std::vector<uint8_t>(32, 0x42)
       << sig71Comp
       << pkCompVec;
    BOOST_CHECK(!IsStrictLegacyP2PKHScriptSig(ss));
}

BOOST_FIXTURE_TEST_CASE(case05_rejects_trailing_script_items, StrictTxVersionFixture) {
    CScript ssExtraPush;
    ssExtraPush << sig71Comp << pkCompVec << std::vector<uint8_t>{0x99};

    CScript ssNop;
    ssNop << sig71Comp << pkCompVec << OP_NOP;

    BOOST_CHECK(!IsStrictLegacyP2PKHScriptSig(ssExtraPush));
    BOOST_CHECK(!IsStrictLegacyP2PKHScriptSig(ssNop));
}

BOOST_FIXTURE_TEST_CASE(case06_rejects_nonminimal_pushes, StrictTxVersionFixture) {
    CScript ssNonMinSig = MakeNonMinimalPush(sig71Comp);
    ssNonMinSig << pkCompVec;

    CScript ssNonMinPk;
    ssNonMinPk << sig71Comp;
    CScript nmPk = MakeNonMinimalPush(pkCompVec);
    ssNonMinPk.insert(ssNonMinPk.end(), nmPk.begin(), nmPk.end());

    BOOST_CHECK(!IsStrictLegacyP2PKHScriptSig(ssNonMinSig));
    BOOST_CHECK(!IsStrictLegacyP2PKHScriptSig(ssNonMinPk));
}

BOOST_FIXTURE_TEST_CASE(case07_rejects_empty_sig, StrictTxVersionFixture) {
    CScript ss;
    ss << OP_0 << pkCompVec;
    BOOST_CHECK(!IsStrictLegacyP2PKHScriptSig(ss));
}

BOOST_FIXTURE_TEST_CASE(case08_rejects_bad_signature_encodings, StrictTxVersionFixture) {
    std::vector<uint8_t> shortSig = MakeShortValidDerSig63();
    CScript ssShort;
    ssShort << shortSig << pkCompVec;

    std::vector<uint8_t> highSSig = MakeHighSForkIdSig();
    CScript ssHighS;
    ssHighS << highSSig << pkCompVec;

    std::vector<uint8_t> noForkIdSig = sig71Comp;
    noForkIdSig.back() = static_cast<uint8_t>(SIGHASH_ALL);
    CScript ssNoForkId;
    ssNoForkId << noForkIdSig << pkCompVec;

    BOOST_CHECK(!IsStrictLegacyP2PKHScriptSig(ssShort));
    BOOST_CHECK(!IsStrictLegacyP2PKHScriptSig(ssHighS));
    BOOST_CHECK(!IsStrictLegacyP2PKHScriptSig(ssNoForkId));
}

BOOST_FIXTURE_TEST_CASE(case09_accepts_v1_v2_pure_p2pkh, StrictTxVersionCoinsFixture) {
    for (int32_t ver : {1, 2}) {
        CMutableTransaction mtx1;
        mtx1.nVersion = ver;
        mtx1.vin.emplace_back(outP2PKH1, validScriptSig1);
        mtx1.vout.emplace_back(Amount(9000), p2pkh2);
        std::string reason;
        BOOST_CHECK(CheckStrictLegacyTxInputs(CTransaction(mtx1), coins, reason));

        CMutableTransaction mtx2;
        mtx2.nVersion = ver;
        mtx2.vin.emplace_back(outP2PKH1, validScriptSig1);
        mtx2.vin.emplace_back(outP2PKH2, validScriptSig2);
        mtx2.vout.emplace_back(Amount(15000), p2pkh1);
        mtx2.vout.emplace_back(Amount(14000), p2pkh2);
        reason.clear();
        BOOST_CHECK(CheckStrictLegacyTxInputs(CTransaction(mtx2), coins, reason));
    }
}

BOOST_FIXTURE_TEST_CASE(case10_rejects_v0_negative_version, StrictTxVersionCoinsFixture) {
    for (int32_t ver : {0, -1}) {
        CMutableTransaction mtx;
        mtx.nVersion = ver;
        mtx.vin.emplace_back(outP2PKH1, validScriptSig1);
        mtx.vout.emplace_back(Amount(9000), p2pkh2);
        std::string reason;
        BOOST_CHECK(!CheckStrictLegacyTxInputs(CTransaction(mtx), coins, reason));
        BOOST_CHECK_EQUAL(reason, "bad-txns-legacy-version-range");
    }
}

BOOST_FIXTURE_TEST_CASE(case11_rejects_non_p2pkh_outputs, StrictTxVersionCoinsFixture) {
    for (int32_t ver : {1, 2}) {
        CMutableTransaction mtxOpRet;
        mtxOpRet.nVersion = ver;
        mtxOpRet.vin.emplace_back(outP2PKH1, validScriptSig1);
        mtxOpRet.vout.emplace_back(Amount(9000), p2pkh2);
        mtxOpRet.vout.emplace_back(Amount(0), opReturn);
        std::string reason1;
        BOOST_CHECK(!CheckStrictLegacyTxInputs(CTransaction(mtxOpRet), coins, reason1));
        BOOST_CHECK_EQUAL(reason1, "bad-txns-legacy-version-non-p2pkh-output");

        CMutableTransaction mtxNonStd;
        mtxNonStd.nVersion = ver;
        mtxNonStd.vin.emplace_back(outP2PKH1, validScriptSig1);
        mtxNonStd.vout.emplace_back(Amount(9000), opTrue);
        std::string reason2;
        BOOST_CHECK(!CheckStrictLegacyTxInputs(CTransaction(mtxNonStd), coins, reason2));
        BOOST_CHECK_EQUAL(reason2, "bad-txns-legacy-version-non-p2pkh-output");
    }
}

BOOST_FIXTURE_TEST_CASE(case12_rejects_non_p2pkh_inputs, StrictTxVersionCoinsFixture) {
    for (int32_t ver : {1, 2}) {
        for (const COutPoint &prev : {outOpTrue, outOp2DropTrue}) {
            CMutableTransaction mtx;
            mtx.nVersion = ver;
            mtx.vin.emplace_back(prev, validScriptSig1);
            mtx.vout.emplace_back(Amount(9000), p2pkh1);
            std::string reason;
            BOOST_CHECK(!CheckStrictLegacyTxInputs(CTransaction(mtx), coins, reason));
            BOOST_CHECK_EQUAL(reason, "bad-txns-legacy-version-non-p2pkh-input");
        }
    }
}

BOOST_FIXTURE_TEST_CASE(case13_accepts_v10_mixed_transaction, StrictTxVersionCoinsFixture) {
    CMutableTransaction mtx;
    mtx.nVersion = 10;
    mtx.vin.emplace_back(outP2PKH1, validScriptSig1);
    mtx.vin.emplace_back(outOp2DropTrue, CScript() << OP_1 << OP_2);
    mtx.vout.emplace_back(Amount(9000), opTrue);
    mtx.vout.emplace_back(Amount(0), opReturn);
    std::string reason;
    BOOST_CHECK(CheckStrictLegacyTxInputs(CTransaction(mtx), coins, reason));
}

BOOST_FIXTURE_TEST_CASE(case14_accepts_coinbase, StrictTxVersionCoinsFixture) {
    for (int32_t ver : {1, 4}) {
        CMutableTransaction cb;
        cb.nVersion = ver;
        cb.vin.emplace_back(COutPoint(), CScript() << 100 << std::vector<uint8_t>{0xde, 0xad});
        cb.vout.emplace_back(Amount(5000000000LL), p2pkh1);
        cb.vout.emplace_back(Amount(0), opReturn);
        CTransaction tx(cb);
        BOOST_REQUIRE(tx.IsCoinBase());
        std::string reason;
        BOOST_CHECK(CheckStrictLegacyTxInputs(tx, coins, reason));
    }
}

BOOST_FIXTURE_TEST_CASE(case15_scriptsig_rejection_reason, StrictTxVersionCoinsFixture) {
    CMutableTransaction mtx;
    mtx.nVersion = 1;
    CScript badSS;
    badSS << std::vector<uint8_t>(36, 0xaa) << sig71Comp << pkCompVec;
    mtx.vin.emplace_back(outP2PKH1, badSS);
    mtx.vout.emplace_back(Amount(9000), p2pkh2);
    std::string reason;
    BOOST_CHECK(!CheckStrictLegacyTxInputs(CTransaction(mtx), coins, reason));
    BOOST_CHECK_EQUAL(reason, "bad-txns-legacy-version-non-p2pkh-scriptsig");
}

BOOST_FIXTURE_TEST_CASE(case16_config_height_boundary, StrictTxVersionFixture) {
    GlobalConfig cfg;
    std::string err;
    BOOST_CHECK(!cfg.SetStrictTxVersionHeight(0, &err));
    BOOST_CHECK(!cfg.SetStrictTxVersionHeight(-5, &err));
    BOOST_CHECK(cfg.SetStrictTxVersionHeight(100, &err));
    BOOST_CHECK(!IsStrictTxVersionEnabled(cfg, 99));
    BOOST_CHECK(IsStrictTxVersionEnabled(cfg, 100));
    BOOST_CHECK(IsStrictTxVersionEnabled(cfg, 101));
    BOOST_CHECK(cfg.GetStrictTxVersionPolicy());
    cfg.SetStrictTxVersionPolicy(false);
    BOOST_CHECK(!cfg.GetStrictTxVersionPolicy());
}

BOOST_FIXTURE_TEST_CASE(case17_edge_opcodes_hybrid_pubkey_sighash_and_bounds, StrictTxVersionCoinsFixture) {
    // OP_1, OP_16, OP_1NEGATE as first item must be rejected
    for (opcodetype op : {OP_1, OP_16, OP_1NEGATE}) {
        CScript ss;
        ss << op << pkCompVec;
        BOOST_CHECK(!IsStrictLegacyP2PKHScriptSig(ss));
    }

    // PUSHDATA2 and PUSHDATA4 non-minimal encodings must be rejected
    {
        CScript ssPd2;
        ssPd2.push_back(OP_PUSHDATA2);
        ssPd2.push_back(static_cast<uint8_t>(sig71Comp.size()));
        ssPd2.push_back(0x00);
        ssPd2.insert(ssPd2.end(), sig71Comp.begin(), sig71Comp.end());
        ssPd2 << pkCompVec;
        BOOST_CHECK(!IsStrictLegacyP2PKHScriptSig(ssPd2));

        CScript ssPd4;
        ssPd4.push_back(OP_PUSHDATA4);
        ssPd4.push_back(static_cast<uint8_t>(sig71Comp.size()));
        ssPd4.push_back(0x00);
        ssPd4.push_back(0x00);
        ssPd4.push_back(0x00);
        ssPd4.insert(ssPd4.end(), sig71Comp.begin(), sig71Comp.end());
        ssPd4 << pkCompVec;
        BOOST_CHECK(!IsStrictLegacyP2PKHScriptSig(ssPd4));
    }

    // Hybrid pubkeys 0x06 and 0x07 must be rejected
    for (uint8_t prefix : {uint8_t{0x06}, uint8_t{0x07}}) {
        std::vector<uint8_t> hybridPk = pkUncompVec;
        hybridPk[0] = prefix;
        CScript ssHybrid;
        ssHybrid << sig71Comp << hybridPk;
        BOOST_CHECK(!IsStrictLegacyP2PKHScriptSig(ssHybrid));
    }

    // Undefined sighash base types (0x40, 0x44) rejected; ANYONECANPAY|FORKID (0xC1) accepted
    for (uint8_t badHt : {uint8_t{0x40}, uint8_t{0x44}}) {
        std::vector<uint8_t> sigBadHt = sig71Comp;
        sigBadHt.back() = badHt;
        CScript ssBadHt;
        ssBadHt << sigBadHt << pkCompVec;
        BOOST_CHECK(!IsStrictLegacyP2PKHScriptSig(ssBadHt));
    }
    for (uint8_t okHt : {uint8_t{0x42}, uint8_t{0x43}, uint8_t{0xC1}}) {
        std::vector<uint8_t> sigOkHt = sig71Comp;
        sigOkHt.back() = okHt;
        CScript ssOkHt;
        ssOkHt << sigOkHt << pkCompVec;
        BOOST_CHECK(IsStrictLegacyP2PKHScriptSig(ssOkHt));
    }

    // Exact 64-byte and 72-byte valid LOW_S DER+FORKID signatures accepted; 74-byte rejected
    {
        std::vector<uint8_t> sig64 = BuildDerSig(
            std::vector<uint8_t>(29, 0x11),
            std::vector<uint8_t>(28, 0x22),
            static_cast<uint8_t>(SIGHASH_ALL | SIGHASH_FORKID));
        BOOST_REQUIRE_EQUAL(sig64.size(), 64U);
        CScript ss64;
        ss64 << sig64 << pkCompVec;
        BOOST_CHECK(IsStrictLegacyP2PKHScriptSig(ss64));

        std::vector<uint8_t> r33(33, 0x11);
        r33[0] = 0x00;
        r33[1] = 0x80;
        std::vector<uint8_t> s32(32, 0x22);
        s32[0] = 0x7f;
        std::vector<uint8_t> sig72 = BuildDerSig(
            r33, s32, static_cast<uint8_t>(SIGHASH_ALL | SIGHASH_FORKID));
        BOOST_REQUIRE_EQUAL(sig72.size(), 72U);
        CScript ss72;
        ss72 << sig72 << pkCompVec;
        BOOST_CHECK(IsStrictLegacyP2PKHScriptSig(ss72));

        std::vector<uint8_t> r35(35, 0x11);
        r35[0] = 0x00;
        r35[1] = 0x80;
        std::vector<uint8_t> sig74 = BuildDerSig(
            r35, s32, static_cast<uint8_t>(SIGHASH_ALL | SIGHASH_FORKID));
        BOOST_REQUIRE_EQUAL(sig74.size(), 74U);
        CScript ss74;
        ss74 << sig74 << pkCompVec;
        BOOST_CHECK(!IsStrictLegacyP2PKHScriptSig(ss74));
    }

    // INT32_MIN version must be rejected cleanly without signed overflow UB
    {
        CMutableTransaction mtxMin;
        mtxMin.nVersion = INT32_MIN;
        mtxMin.vin.emplace_back(outP2PKH1, validScriptSig1);
        mtxMin.vout.emplace_back(Amount(9000), p2pkh2);
        std::string reason;
        BOOST_CHECK(!CheckStrictLegacyTxInputs(CTransaction(mtxMin), coins, reason));
        BOOST_CHECK_EQUAL(reason, "bad-txns-legacy-version-range");
    }
}

BOOST_FIXTURE_TEST_CASE(case18_checktxinputs_uses_passed_config, StrictTxVersionCoinsFixture) {
    DummyConfig dummyRegtest(CBaseChainParams::REGTEST);
    BOOST_CHECK_EQUAL(dummyRegtest.GetChainParams().GetConsensus().strictTxVersionHeight, 1);
    BOOST_CHECK_EQUAL(dummyRegtest.GetStrictTxVersionHeight(), 1);
    BOOST_CHECK(IsStrictTxVersionEnabled(dummyRegtest, 1));

    const int32_t savedHeight = testConfig.GetStrictTxVersionHeight();
    std::string err;
    BOOST_REQUIRE(testConfig.SetStrictTxVersionHeight(500, &err));

    GlobalConfig callerCfg;
    BOOST_REQUIRE(callerCfg.SetStrictTxVersionHeight(10, &err));
    BOOST_CHECK(IsStrictTxVersionEnabled(callerCfg, 50));

    CMutableTransaction badLegacy;
    badLegacy.nVersion = 1;
    badLegacy.vin.emplace_back(outP2PKH1, validScriptSig1);
    badLegacy.vout.emplace_back(Amount(9000), p2pkh2);
    badLegacy.vout.emplace_back(Amount(0), opReturn);

    CValidationState stateEnforced;
    BOOST_CHECK(!Consensus::CheckTxInputs(callerCfg, CTransaction(badLegacy), stateEnforced, coins, 50));
    BOOST_CHECK_EQUAL(stateEnforced.GetRejectReason(), "bad-txns-legacy-version-non-p2pkh-output");

    BOOST_REQUIRE(testConfig.SetStrictTxVersionHeight(savedHeight, &err));
}

BOOST_FIXTURE_TEST_CASE(case19_coinsdb_cursor_bestblock_matches_snapshot, StrictTxVersionCoinsFixture) {
    CoinsDB db(16 * 1024 * 1024, 1024 * 1024, CoinsDB::MaxFiles::Default(), /*fMemory=*/true, /*fWipe=*/true);

    {
        std::unique_ptr<CCoinsViewDBCursor> curInit(db.Cursor());
        BOOST_CHECK(curInit->GetBestBlock().IsNull());
    }

    const uint256 block1 = MakeTxId(0xb1);
    const uint256 block2 = MakeTxId(0xb2);

    {
        CoinsDBSpan span1(db);
        span1.AddCoin(outP2PKH1, CoinWithScript::MakeOwning(CTxOut(Amount(10000), p2pkh1), 1, false), false, 0);
        span1.SetBestBlock(block1);
        BOOST_REQUIRE(span1.TryFlush() == CoinsDBSpan::WriteState::ok);
    }
    BOOST_REQUIRE(db.Flush());

    {
        CoinsDBSpan span2(db);
        span2.AddCoin(outP2PKH2, CoinWithScript::MakeOwning(CTxOut(Amount(20000), p2pkh2), 2, false), false, 0);
        span2.SetBestBlock(block2);
        BOOST_REQUIRE(span2.TryFlush() == CoinsDBSpan::WriteState::ok);
    }

    std::unique_ptr<CCoinsViewDBCursor> cur(db.Cursor());
    BOOST_CHECK_EQUAL(cur->GetBestBlock().GetHex(), block1.GetHex());

    std::vector<COutPoint> diskKeys;
    while (cur->Valid()) {
        COutPoint key;
        CoinWithScript coin;
        BOOST_REQUIRE(cur->GetKey(key));
        BOOST_REQUIRE(cur->GetValue(coin));
        diskKeys.push_back(key);
        cur->Next();
    }
    BOOST_REQUIRE_EQUAL(diskKeys.size(), 1U);
    BOOST_CHECK(diskKeys[0] == outP2PKH1);
}


BOOST_FIXTURE_TEST_CASE(case20_blackhole_exact_match, StrictTxVersionFixture) {
    const CScript exact = CScript() << OP_DUP << OP_HASH160
        << ParseHex("0000000000000000000000000000000000000000")
        << OP_EQUALVERIFY << OP_CHECKSIG;
    BOOST_CHECK(exact.IsBlackHoleAddress());

    CScript oneByteOff = exact;
    oneByteOff[10] = 1;
    BOOST_CHECK(!oneByteOff.IsBlackHoleAddress());
    CScript shortScript(exact.begin(), exact.end() - 1);
    BOOST_CHECK(!shortScript.IsBlackHoleAddress());
    CScript longScript = exact;
    longScript << OP_0;
    BOOST_CHECK(!longScript.IsBlackHoleAddress());
    const CScript p2shLike = CScript() << OP_HASH160
        << ParseHex("0000000000000000000000000000000000000000") << OP_EQUAL;
    BOOST_CHECK(!p2shLike.IsBlackHoleAddress());
}


BOOST_FIXTURE_TEST_CASE(case21_input_coin_edge_cases, StrictTxVersionCoinsFixture) {
    std::string reason;

    CMutableTransaction missing;
    missing.nVersion = 1;
    missing.vin.emplace_back(COutPoint(MakeTxId(0xee), 0), validScriptSig1);
    missing.vout.emplace_back(Amount(9000), p2pkh2);
    BOOST_CHECK(!CheckStrictLegacyTxInputs(CTransaction(missing), coins, reason));
    BOOST_CHECK_EQUAL(reason, "bad-txns-legacy-version-non-p2pkh-input");

    CCoinsViewCache spentCoins(emptyView);
    spentCoins.AddCoin(outP2PKH1, CoinWithScript::MakeOwning(CTxOut(Amount(10000), p2pkh1), 10, false), true, 1);
    spentCoins.SpendCoin(outP2PKH1);
    reason.clear();
    BOOST_CHECK(!CheckStrictLegacyTxInputs(CTransaction(missing), spentCoins, reason));

    CMutableTransaction partial;
    partial.nVersion = 2;
    partial.vin.emplace_back(outP2PKH1, validScriptSig1);
    partial.vin.emplace_back(outP2PKH2, validScriptSig2);
    partial.vin.emplace_back(outOpTrue, validScriptSig1);
    partial.vout.emplace_back(Amount(9000), p2pkh1);
    reason.clear();
    BOOST_CHECK(!CheckStrictLegacyTxInputs(CTransaction(partial), coins, reason));
    BOOST_CHECK_EQUAL(reason, "bad-txns-legacy-version-non-p2pkh-input");

    CMutableTransaction oneBadScriptSig;
    oneBadScriptSig.nVersion = 1;
    oneBadScriptSig.vin.emplace_back(outP2PKH1, validScriptSig1);
    CScript bad;
    bad << std::vector<uint8_t>(36, 0x41) << sig71Uncomp << pkUncompVec;
    oneBadScriptSig.vin.emplace_back(outP2PKH2, bad);
    oneBadScriptSig.vout.emplace_back(Amount(9000), p2pkh2);
    reason.clear();
    BOOST_CHECK(!CheckStrictLegacyTxInputs(CTransaction(oneBadScriptSig), coins, reason));
    BOOST_CHECK_EQUAL(reason, "bad-txns-legacy-version-non-p2pkh-scriptsig");
}

BOOST_FIXTURE_TEST_CASE(case22_overlong_signature_shape_does_not_verify, StrictTxVersionFixture) {
    uint256 hash;
    std::memset(hash.begin(), 7, 32);
    std::vector<uint8_t> der;
    BOOST_REQUIRE(keyComp.Sign(hash, der));
    std::vector<uint8_t> sig = der;
    sig.push_back(static_cast<uint8_t>(SIGHASH_ALL | SIGHASH_FORKID));
    CScript good;
    good << sig << pkCompVec;
    BOOST_CHECK(IsStrictLegacyP2PKHScriptSig(good));
    BOOST_CHECK(pubComp.Verify(hash, der));

    const size_t rlen = sig[3];
    std::vector<uint8_t> overlong = sig;
    ++overlong[1];
    overlong[5 + rlen] = static_cast<uint8_t>(overlong[5 + rlen] + 1);
    overlong.insert(overlong.begin() + 6 + rlen, 0x01);
    CScript shaped;
    shaped << overlong << pkCompVec;
    BOOST_CHECK(IsStrictLegacyP2PKHScriptSig(shaped));
    BOOST_CHECK(!pubComp.Verify(hash, std::vector<uint8_t>(overlong.begin(), overlong.end() - 1)));

    std::vector<uint8_t> zeroPadded = sig;
    ++zeroPadded[1];
    zeroPadded[5 + rlen] = static_cast<uint8_t>(zeroPadded[5 + rlen] + 1);
    zeroPadded.insert(zeroPadded.begin() + 6 + rlen, 0x00);
    CScript padded;
    padded << zeroPadded << pkCompVec;
    BOOST_CHECK(!IsStrictLegacyP2PKHScriptSig(padded));
}

BOOST_AUTO_TEST_SUITE_END()
