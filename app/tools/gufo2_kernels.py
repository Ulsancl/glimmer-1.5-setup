"""Generate patches for the isolated gfx1151 W4A8 build from the verified Gufo1 tree."""

def once(text,old,new):
    if text.count(old)!=1:raise ValueError('Unexpected source: '+old[:90])
    return text.replace(old,new)

env_header=r'''#pragma once
#include <cstdlib>
#include <string_view>

namespace muse_glimmer::local_tune {
// Read the process's settings once, before initiating inference.
inline int Number(const char* name) {
  char value[16] = {};
  std::size_t length = 0;
  if (getenv_s(&length, value, sizeof(value), name) != 0 || length <= 1)
    return 0;
  const std::string_view text(value);
  if (text == "1") return 1;
  if (text == "2") return 2;
  if (text == "8") return 8;
  if (text == "16") return 16;
  if (text == "32") return 32;
  return 0;
}
struct Settings {
  bool pair_ffn = Number("GUFO2_FFN")==1;
  bool tiled_head = Number("GUFO2_HEAD")==1;
  int draft = Number("GUFO2_DRAFT");
  bool draft_head = Number("GUFO2_DHEAD")==1;
  int waves = Number("GUFO2_WAVES");
  bool choose_depth = Number("GUFO2_DEPTH")==1;
  bool trace = Number("GUFO2_TRACE")==1;
  bool copy = Number("GUFO2_COPY")==1;
};
inline const Settings& Get() {
  static const Settings settings;
  return settings;
}
}  // namespace muse_glimmer::local_tune
'''
include='#include "muse_glimmer/gguf/hip/local_tune.hpp"\n'

ffn_pair=r'''// One dispatch for two independent packed 6656 -> 19968 projections.
// Adjacent workgroups compute the same channel range in gate and up.
// Every group uses the exact WMMA kernel and its original reduction tree.
struct FfnPair {
  static constexpr bool grouped = false;
  const Q4* weights[2];
  float* out[2];
  __device__ Projection Select(unsigned& block) const {
    const unsigned which = block & 1U;
    block >>= 1U;
    return {weights[which], out[which], 19968};
  }
};

'''

project_pair=r'''void Workspace::ProjectFfnPair(const GgufDeviceTensor& gate, const GgufDeviceTensor& up,
                               float* out_gate, float* out_up, hipStream_t stream) const {
  if (layout_ != GgufLayout::kW4A8 || width_ != 6656 || !rows_ || rows_ > 16 ||
      !out_gate || !out_up || out_gate == out_up)
    throw std::invalid_argument("Muse W4A8: invalid paired FFN activation");
  for (const auto* w : {&gate, &up})
    if (!SupportedMatrix(*w) || w->layout != layout_ || w->cols != width_ ||
        w->rows != 19968)
      throw std::invalid_argument("Muse W4A8: invalid paired FFN matrix");
  const FfnPair both{{static_cast<const Q4*>(gate.data), static_cast<const Q4*>(up.data)},
                     {out_gate, out_up}};
  ProjectTiles(both, 2 * 19968, stream);
}

'''

wave_tuning=r'''  // The 8/16/32-wave variants fold exactly the same partials in
  // registers or LDS. Never alter multi-tile prefill dispatch.
  if (layout_ == GgufLayout::kW4A8 && tiles == 1 && !Outputs::grouped) {
    auto single = [&]<int W>() {
      if (rows_ <= 4) return launch.template operator()<true,1,4,W>(1,0);
      if (rows_ == 5) return launch.template operator()<true,1,5,W>(1,0);
      if (rows_ <= 8) return launch.template operator()<true,1,8,W>(1,0);
      if (rows_ == 9) return launch.template operator()<true,1,9,W>(1,0);
      return launch.template operator()<true,1,16,W>(1,0);
    };
    switch (local_tune::Get().waves) {
      case 8: return single.template operator()<8>();
      case 16: return single.template operator()<16>();
      case 32: return single.template operator()<32>();
    }
  }
'''

head_copy=r'''// A second layout only. The target's original canonical head remains shared
// and immutable for unmodified DFlash, FP32 and diagnostic readout paths.
GgufDeviceTensor CloneHead(const GgufDeviceTensor& original,
                           native::DeviceBuffer& storage, hipStream_t stream) {
  if (!SupportedMatrix(original) || original.layout != GgufLayout::kCanonical ||
      original.cols != 6656 || original.rows != 202048 ||
      original.row_bytes != 26 * sizeof(Q4))
    throw std::invalid_argument("Muse W4A8: unexpected shared output shape");
  const auto bytes = original.rows * original.row_bytes;
  storage.Resize(bytes);
  Check(hipMemcpyAsync(storage.data(), original.data, bytes,
                       hipMemcpyDeviceToDevice, stream), "copy target head");
  Repack<26><<<original.rows / kChannels, kRepackThreads, 0, stream>>>(
      static_cast<Q4*>(storage.data()));
  Check(hipGetLastError(), "tile target head");
  Check(hipStreamSynchronize(stream), "publish tiled head to drafter");
  auto tiled = original;
  tiled.data = storage.data();
  tiled.layout = GgufLayout::kW4A8;
  return tiled;
}

'''

def matrix(read,write):
    path='gguf/hip/w4a8.hpp'
    s=read(path)
    s=once(s,'// One engine stream',r'''GgufDeviceTensor CloneHead(const GgufDeviceTensor& original,
                           native::DeviceBuffer& storage, hipStream_t stream);

// One engine stream''')
    s=once(s,'private:',r'''  void ProjectFfnPair(const GgufDeviceTensor& gate, const GgufDeviceTensor& up,
                      float* out_gate, float* out_up, hipStream_t stream) const;

private:''')
    write(path,s)
    path='gguf/hip/w4a8.hip'
    s=include+read(path)
    s=once(s,'struct Attention {',ffn_pair+'struct Attention {')
    s=once(s,'void Workspace::Allocate(',head_copy+'void Workspace::Allocate(')
    s=once(s,'  auto dispatch = [&]<bool Tiled>() {',wave_tuning+'  auto dispatch = [&]<bool Tiled>() {')
    s=once(s,'void Workspace::ProjectAttention(',project_pair+'void Workspace::ProjectAttention(')
    write(path,s)

def target(read,write):
    path='gguf/hip/gguf_engine_hip.hpp'
    s=once(read(path),'  const GgufDeviceTensor& DraftHead() const;',
           '  const GgufDeviceTensor& DraftHead() const;\n  const GgufDeviceTensor& Int8Head() const;')
    write(path,s)
    path='gguf/hip/gguf_engine_hip.hip'
    s=include+read(path)
    s=once(s,'  w4a8::Workspace int8_input;',r'''  w4a8::Workspace int8_input;
  native::DeviceBuffer accelerated_storage;
  GgufDeviceTensor accelerated_head;
  const GgufDeviceTensor& OutputMatrix() const {
    return accelerated_head.data ? accelerated_head : model->Get(GgufRole::kOutput);
  }''')
    s=once(s,'      report.claim.activations += w4a8::Workspace::kBytes;',r'''      report.claim.activations += w4a8::Workspace::kBytes;
      if (local_tune::Get().tiled_head)
        report.claim.activations += 202048ULL * 26 * 144;''')
    s=once(s,'          int8_input.Allocate(stream);',r'''          int8_input.Allocate(stream);
        if (options.w4a8) {
          const auto& cfg = local_tune::Get();
          if (cfg.tiled_head)
            accelerated_head = w4a8::CloneHead(model->Get(GgufRole::kOutput), accelerated_storage, stream);
          Log("Muse Gufo2 W4A8 ffn=" + std::to_string(cfg.pair_ffn) +
              " tiled_head=" + std::to_string(bool(accelerated_head.data)) +
              " waves=" + std::to_string(cfg.waves));
        }''')
    s=once(s,'    if (ffn_gate.layout == GgufLayout::kCompact && options.narrow_rows &&',r'''    if (options.w4a8 && !options.stage_timers && rows<=16 &&
        local_tune::Get().pair_ffn) {
      if (spans_on) {
        const auto width = plan::LaunchWidth(rows, true, true, ffn_gate.type);
        options.profile->AddWidth(width);
        options.profile->AddWidth(width);
      }
      Timed(false, [&] {
        int8_input.ProjectFfnPair(ffn_gate, ffn_up, F(mlp_gate), F(mlp_up), stream);
      });
    } else if (ffn_gate.layout == GgufLayout::kCompact && options.narrow_rows &&''')
    s=once(s,'    const auto& out = model->Get(GgufRole::kOutput);\n    InputNorm(residual,',
           '    const auto& out = OutputMatrix();\n    InputNorm(residual,')
    s=once(s,'const GgufDeviceTensor& GgufEngine::DraftHead() const {',r'''const GgufDeviceTensor& GgufEngine::Int8Head() const {
  return impl_->OutputMatrix();
}
const GgufDeviceTensor& GgufEngine::DraftHead() const {''')
    write(path,s)

def candidate(read,write):
    write('gguf/hip/local_tune.hpp',env_header)
    matrix(read,write)
    target(read,write)
    draft(read,write)
    adaptive(read,write)
    copy_proposal(read,write)

draft_enable=r'''    if (uniform_q4) {
      const auto& cfg = local_tune::Get();
      const int level = cfg.draft == 1 || cfg.draft == 2 ? cfg.draft : 0;
      if (level || cfg.draft_head) {
        packed.Allocate(stream);
        enable_dhead = cfg.draft_head;
      }
      auto tile = [&](DeviceTensor& w) {
        w4a8::RepackLayer(w.buffer.data(), w.View(), stream);
        w.tiled = true;
      };
      // FC contracts 33280 coefficients and retains its exact GGUF route.
      // All other eligible projections have input width 4096, 6656 or 19968.
      if (level) {
        for (auto& b : blocks) {
          tile(b.ffn_gate);
          tile(b.ffn_up);
          tile(b.ffn_down);
          if (level==2) {
            tile(b.attn_q);
            tile(b.attn_k);
            tile(b.attn_v);
            tile(b.attn_output);
          }
        }
        Check(hipStreamSynchronize(stream),"finish DFlash layer repack");
      }
      Log("Muse Gufo2 DFlash-2 draft=" + std::to_string(level) +
          " draft_head=" + std::to_string(enable_dhead));
    }
'''

def draft(read,write):
    path='draft/hip/hip_drafter.hip'
    s=include+read(path)
    s=once(s,'  const float* f32() const',r'''  bool tiled = false;
  GgufDeviceTensor View() const {
    return {buffer.data(), type, in, out, RowBytes(type, in),
            tiled ? GgufLayout::kW4A8 : GgufLayout::kCanonical};
  }
  const float* f32() const''')
    s=once(s,'  bool confidence = false;',r'''  bool confidence = false;
  w4a8::Workspace packed;
  bool enable_dhead = false;''')
    s=once(s,'    Log(plan::DescribeMemory(report.claim, context, options.kv_fp32));',r'''    const auto& cfg = local_tune::Get();
    if (c.dflash2 && (cfg.draft_head || cfg.draft==1 || cfg.draft==2))
      report.claim.activations += w4a8::Workspace::kBytes;
    Log(plan::DescribeMemory(report.claim, context, options.kv_fp32));''')
    s=once(s,'    report.load_seconds =',draft_enable+'    report.load_seconds =')
    s=once(s,'               std::size_t rows) {\n    if (options.narrow_rows)  // M4:',r'''               std::size_t rows, bool input_ready = false) {
    if (w.tiled) {
      if (!input_ready)
        packed.Prepare(in, rows, w.in, stream, nullptr, 0.F, GgufLayout::kW4A8);
      packed.Project(w.View(), out, stream);
      return;
    }
    if (options.narrow_rows)  // M4:''')
    for call,ready in [('blocks[l].attn_k, F(normed), F(k), n','l!=0'),
                       ('blocks[l].attn_v, F(normed), F(v), n','true'),
                       ('b.attn_k, attn_in, F(k), rows','true'),
                       ('b.attn_v, attn_in, F(v), rows','true'),
                       ('b.ffn_up, ffn_in, F(up), rows','true')]:
        s=once(s,'Project('+call+');','Project('+call+', '+ready+');')
    s=once(s,'      const auto& head = engine->DraftHead();',r'''      const bool fast_head = enable_dhead && engine->HasUniformQ4() && engine->options().w4a8;
      const auto& head = fast_head ? engine->Int8Head() : engine->DraftHead();''')
    s=once(s,'Select(head, engine->HasUniformQ4(), anchor, ids_out, choose);',
           'Select(head, engine->HasUniformQ4(), anchor, ids_out, choose, fast_head);')
    s=once(s,'std::span<TokenId> result, bool choose) {','std::span<TokenId> result, bool choose, bool fast_head) {')
    s=once(s,'    if (options.narrow_rows)\n      gguf_ops::KQuantMatmul(\n          head.type,',r'''    if (fast_head) {
      packed.Prepare(F(branch), n, head.cols, stream, nullptr, 0.F, head.layout);
      packed.Project(head, F(draft_logits), stream);
    } else if (options.narrow_rows)
      gguf_ops::KQuantMatmul(
          head.type,''')
    write(path,s)

def adaptive(read,write):
    path='gguf/spec_decoder.cpp'
    s=include+'#include <chrono>\n#include <cstdio>\n'+read(path)
    s=once(s,'    const bool profiled = profile_ && n > 0;',r'''    // The confidence filter only limits target rows after proposal. Bound
    // the draft work as well. n already accounts for caller and cache limits.
    const auto& tune = local_tune::Get();
    const auto maximum = n;
    if (tune.choose_depth) {
      const auto previous = last_accepted_.value_or(3);
      const std::size_t cap = previous < 2 ? 4 : previous < 5 ? 7 : 15;
      n = std::min(n, cap);
    }
    using Clock = std::chrono::steady_clock;
    const bool report = tune.trace && n;
    bool copied = false;
    const auto start = report ? Clock::now() : Clock::time_point{};
    const bool profiled = profile_ && n > 0;''')
    s=once(s,'        drafts = drafter_->Propose(anchor, length, n);',r'''        // The pending anchor has been sampled but has no KV row yet.
        // Only read past (committed) token IDs, never rejected draft rows.
        if (tune.copy && !cooldown_ && maximum >= 4 &&
            working.config().can_use_unmodified_argmax() &&
            !working.config().logprobs && working.CanSelectArgmax(0)) {
          drafts = session_.CopyProposal(anchor, maximum);
          if (!drafts.empty() && drafter_->FlushForCopy()) {
            copied = true;
            n = maximum;
          }
        }
        if (!copied) {
          drafts = drafter_->Propose(anchor, length, n);
          if (cooldown_) --cooldown_;
        }''')
    s=once(s,'    const std::size_t proposals = block.size() - 1;',r'''    const std::size_t proposals = block.size() - 1;
    const auto verify_start = report ? Clock::now() : Clock::time_point{};''')
    s=once(s,'    if (proposals > 0)\n      last_accepted_',r'''    if (copied && out.draft_accepted_tokens < 2)
      cooldown_ = 4;
    if (report) {
      const auto done = Clock::now();
      using Millis = std::chrono::duration<double,std::milli>;
      // Counts only. Never log prompts, generated tokens, or selector data.
      std::fprintf(stderr, "gufo2.round requested=%zu proposed=%zu accepted=%zu emitted=%zu draft_ms=%.3f verify_ms=%.3f copy=%d\n",
                   n, proposals, out.draft_accepted_tokens,
                   out.selections.size()-published_before,
                   Millis(verify_start-start).count(), Millis(done-verify_start).count(), int(copied));
    }
    if (proposals > 0)
      last_accepted_''')
    write(path,s)
    path='runner.cpp'
    s=include+read(path)
    s=once(s,'      setup.speculation.drafter = std::move(drafter);',r'''      const auto& tune = local_tune::Get();
      if (tune.draft || tune.draft_head) {
        setup.identity_extra += "\ngufo2-draft=" + std::to_string(tune.draft)
                             + "\ngufo2-dhead=" + std::to_string(tune.draft_head);
      }
      setup.speculation.drafter = std::move(drafter);''')
    write(path,s)

lookup=r'''#pragma once
#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <vector>

namespace muse_glimmer::local_tune {
// Search the current session only. A tag denotes an embedding override.
// A match stops at special markers, the beginning of a turn, or 64 tokens.
template<class History>
std::vector<std::int32_t> Lookup(const History& history, std::int32_t anchor,
                                 std::size_t maximum) {
  constexpr std::size_t minimum = 12;
  constexpr std::size_t limit = 64;
  const std::size_t n = history.size();
  const auto valid = [](const auto& e) {
    return e.tag == 0 && e.id >= 0 && e.id < 200000;
  };
  if (anchor < 0 || anchor >= 200000 || n < 2*minimum+3 || maximum<4)
    return {};
  const std::size_t ceiling = std::min<std::size_t>(maximum, 15);
  std::size_t matched = 0, start = 0, count = 0;
  // Non-overlapping prior occurrence, with four or more usable followers.
  const auto stop = n - (minimum-1);
  for (std::size_t j = stop - 4; j >= minimum; --j) {
    const auto& prior = history[j-1];
    if (prior.id!=anchor || !valid(prior)) continue;
    std::size_t k = 1;
    while (k < limit && k < j && k < n-j) {
      const auto& earlier = history[j-1-k];
      const auto& later = history[n-k];
      if (!valid(earlier) || !valid(later) || earlier.id != later.id) break;
      ++k;
    }
    if (k < minimum || k<=matched) continue;
    std::size_t available = 0;
    while (available < ceiling && j+available < stop && valid(history[j+available]))
      ++available;
    if (available < 4) continue;
    matched=k;start=j;count=available;
    if (matched == limit) break;
  }
  std::vector<std::int32_t> result;
  result.reserve(count);
  for (std::size_t i=0;i<count;++i) result.push_back(history[start+i].id);
  return result;
}
}  // namespace muse_glimmer::local_tune
'''

def copy_proposal(read,write):
    write('gguf/local_lookup.hpp',lookup)
    path='session.hpp'
    s='#include "muse_glimmer/gguf/local_lookup.hpp"\n'+read(path)
    s=once(s,'  void SetObserver(RowObserver* observer)',r'''  std::vector<std::int32_t> CopyProposal(std::int32_t anchor, std::size_t maximum) const {
    return local_tune::Lookup(history_, anchor, maximum);
  }
  void SetObserver(RowObserver* observer)''')
    write(path,s)
    path='gguf/spec_decoder.hpp'
    s=once(read(path),'  virtual bool SetConfidenceVerification(bool)',r'''  virtual bool FlushForCopy() { return false; }
  virtual bool SetConfidenceVerification(bool)''')
    s=once(s,'    last_accepted_.reset();','    last_accepted_.reset();\n    cooldown_ = 0;')
    s=once(s,'  bool adaptive_ = false;','  unsigned cooldown_ = 0;\n  bool adaptive_ = false;')
    write(path,s)
    path='gguf/drafter_source.hpp'
    s=once(read(path),'  bool SetConfidenceVerification(bool on) override {',r'''  // Settle only retained taps before letting the target write a new block.
  bool FlushForCopy() override { Flush(); return true; }
  bool SetConfidenceVerification(bool on) override {''')
    write(path,s)
