"""Isolated GGUF Q6_K embedding/head routes around a verified W4A8 trunk."""
from gufo2_kernels import once

hybrid=r'''#pragma once
#include <cstdlib>
#include <stdexcept>
#include <string>
#include "muse_glimmer/gguf/gguf_files.hpp"
namespace muse_glimmer::hybrid {
inline const std::string& Mode() {
  static const std::string mode=[]() -> std::string {
    char value[24]{};
    std::size_t n=0;
    if(getenv_s(&n, value, sizeof(value), "GUFO3_Q6")!=0)
      throw std::invalid_argument("GUFO3_Q6 is too long");
    std::string v=n>1?value:"both";
    if(v!="both" && v!="embed" && v!="head")
      throw std::invalid_argument("GUFO3_Q6 must be both, embed or head");
    return v;
  }();
  return mode;
}
inline bool IsHybrid(const GgufFiles& f) {
  return f.file_size==16379702464ULL && f.tensors.size()==731 &&
      f.Find(GgufRole::kTokenEmbd).type==QuantType::kQ6_K &&
      f.Find(GgufRole::kOutput).type==QuantType::kQ6_K;
}
inline bool Boundary(GgufRole role) {
  return role==GgufRole::kTokenEmbd || role==GgufRole::kOutput;
}
inline bool UseSibling(GgufRole role) {
  return (role==GgufRole::kTokenEmbd && Mode()=="head") ||
         (role==GgufRole::kOutput && Mode()=="embed");
}
}  // namespace muse_glimmer::hybrid
'''
header='#include "muse_glimmer/gguf/hybrid.hpp"\n'
select=r'''  // Keep one allocation per tensor. A single-component experiment reads
  // only its complementary Q4 tensor from the original sibling file.
  std::optional<GgufFiles> sibling;
  if (hybrid::IsHybrid(files) && hybrid::Mode()!="both") {
    auto filename=files.model.parent_path() / "Glimmer-OpenUncensored-Q4_U.gguf";
    sibling.emplace(OpenGgufFiles(filename));
    if (sibling->file_size!=15686273728ULL ||
        sibling->chat_template!=files.chat_template ||
        !w4a8::IsUniformCandidate(*sibling) || hybrid::IsHybrid(*sibling))
      throw std::invalid_argument("Gufo3 expected a Q4_U sibling");
  }
  const auto pick=[&](std::size_t i)->const GgufTensor& {
    const auto& t=files.tensors[i];
    if (!sibling || !hybrid::UseSibling(t.role)) return t;
    const auto& other=sibling->Find(t.role);
    if (other.dims!=t.dims || other.type!=QuantType::kQ4_K ||
        other.bytes!=756467712ULL)
      throw std::invalid_argument("Gufo3 mismatched sibling tensor");
    return other;
  };
'''

def changes(read,write):
    write('gguf/hybrid.hpp',hybrid)
    path='gguf/hip/w4a8.hip'
    s=header+read(path)
    s=once(s,'  std::size_t matrices = 0;\n  for (const auto& t : files.tensors) {',
           '  const bool mixed=hybrid::IsHybrid(files);\n  std::size_t matrices = 0;\n  for (const auto& t : files.tensors) {')
    s=once(s,'    if (t.type != QuantType::kQ4_K)\n      return false;',
           '    if (mixed && hybrid::Boundary(t.role)) continue;\n    if (t.type != QuantType::kQ4_K)\n      return false;')
    s=once(s,'  return matrices == 418;','  return matrices == (mixed ? 416 : 418);')
    write(path,s)
    path='gguf/hip/gguf_device_model.hip'
    s=header+'#include <optional>\n'+read(path)
    assert s.count('const auto& t = files.tensors[i];')==2
    s=s.replace('const auto& t = files.tensors[i];','const auto& t = pick(i);')
    s=once(s,'  buffers_.resize(count);',select+'  buffers_.resize(count);')
    s=once(s,'  auto upload = gufo::hip::WeightUpload::Create(gguf.regions(), &error);',r'''  std::optional<OpenGguf> other;
  std::vector<gufo::core::GgufMappedRegion> regions{gguf.regions().front()};
  if (sibling) {
    other.emplace(*sibling);
    regions.push_back(other->regions().front());
  }
  auto upload = gufo::hip::WeightUpload::Create(regions, &error);''')
    s=once(s,'      if (!upload->Copy(0, t.offset,',r'''      const auto shard = sibling && hybrid::UseSibling(t.role) ? 1U : 0U;
      if (!upload->Copy(shard, t.offset,''')
    write(path,s)
    path='gguf/hip/gguf_engine_hip.hip'
    s=header+read(path)
    s=once(s,'    const bool check_uniform = w4a8::IsUniformCandidate(files);',r'''    const bool mixed=hybrid::IsHybrid(files);
    const bool check_uniform = w4a8::IsUniformCandidate(files);''')
    s=once(s,'      if (local_tune::Get().tiled_head)','      if (local_tune::Get().tiled_head && (!mixed || hybrid::Mode()=="embed"))')
    s=once(s,'      if (check_uniform) {',r'''      const auto q6out=model->Get(GgufRole::kOutput).type==QuantType::kQ6_K;
      const auto q6embed=model->Get(GgufRole::kTokenEmbd).type==QuantType::kQ6_K;
      if (mixed) {
        if (q6out != (hybrid::Mode()!="embed") || q6embed != (hybrid::Mode()!="head"))
          throw std::invalid_argument("Gufo3 Q6_K selection mismatch");
        Log("Muse Gufo3 Q6_K mode=" + hybrid::Mode() +
            " embedding=" + std::string(q6embed?"Q6_K":"Q4_K") +
            " output=" + std::string(q6out?"Q6_K":"Q4_K"));
      }
      if (check_uniform) {''')
    s=once(s,'          if (!IsVectorRole(weight.role))\n            matrices.push_back(model->Get(weight.role, weight.layer));',
           r'''          if (!IsVectorRole(weight.role)) {
            const auto& stored=model->Get(weight.role, weight.layer);
            if (mixed && hybrid::Boundary(weight.role) &&
                stored.type==QuantType::kQ6_K) continue;
            matrices.push_back(stored);
          }
        if (matrices.size()!=418U-unsigned(q6out)-unsigned(q6embed))
          throw std::invalid_argument("Gufo3 unexpected uniform matrix count");''')
    s=once(s,'        if (!uniform_q4 && options.w4a8)',r'''        if (mixed && uniform_q4)
          Log("Muse Gufo3 verified uniform matrices=" + std::to_string(matrices.size()));
        if (!uniform_q4 && options.w4a8)''')
    s=once(s,'          if (cfg.tiled_head)','          if (cfg.tiled_head && !q6out)')
    s=once(s,'(options.w4a8 ? "W4A8 enabled for target projections and head, "',
           '(options.w4a8 ? (q6out ? "W4A8 trunk, FP32 x Q6_K head, " : "W4A8 enabled for target projections and head, ")')
    s=once(s,'    InputNorm(residual, model->Get(GgufRole::kOutputNorm).f32(), F(head_norm),\n              rows, out.layout);',r'''    const bool uniform_head = uniform_q4 && out.type==QuantType::kQ4_K;
    if (options.w4a8 && !uniform_head) {
      if (out.type!=QuantType::kQ6_K || out.layout!=GgufLayout::kCanonical)
        throw std::logic_error("Gufo3 unexpected precision for raw head");
      gguf_ops::RmsNorm(residual, model->Get(GgufRole::kOutputNorm).f32(),
                        F(head_norm), rows, H(), t.rms_eps, stream);
    } else {
      InputNorm(residual, model->Get(GgufRole::kOutputNorm).f32(), F(head_norm),
                rows, out.layout);
    }''')
    s=once(s,'    if (options.w4a8) {\n      int8_input.Project(out,','    if (options.w4a8 && uniform_head) {\n      int8_input.Project(out,')
    s=once(s,'!(uniform_q4 && options.narrow_rows))','!(uniform_head && options.narrow_rows))')
    s=once(s,'gguf_ops::MatmulRoute{options.gemv_decode, true, false, uniform_q4}', 'gguf_ops::MatmulRoute{options.gemv_decode, true, false, uniform_head}')
    s=once(s,'n, gguf_ops::MatmulRoute{true, true, false, uniform_q4}, stream);',
           'n, gguf_ops::MatmulRoute{true, true, false, uniform_q4 && out.type==QuantType::kQ4_K}, stream);')
    write(path,s)
    path='draft/hip/hip_drafter.hip'
    s=read(path)
    s=once(s,'      const bool fast_head = enable_dhead && engine->HasUniformQ4() && engine->options().w4a8;',r'''      const bool shared_uniform = engine->HasUniformQ4() &&
                                  engine->DraftHead().type==QuantType::kQ4_K;
      const bool fast_head = enable_dhead && shared_uniform && engine->options().w4a8;''')
    s=once(s,'Select(head, engine->HasUniformQ4(), anchor, ids_out, choose, fast_head);',
           'Select(head, shared_uniform, anchor, ids_out, choose, fast_head);')
    write(path,s)
    path='runner.cpp'
    s=header+read(path)
    s=once(s,'    if (w4a8 && *w4a8)\n      setup.identity_extra += "\\nactivations=int8";',r'''    if (w4a8 && *w4a8)
      setup.identity_extra += "\nactivations=int8";
    setup.identity_extra += "\ngufo3-q6=" + hybrid::Mode();''')
    write(path,s)
