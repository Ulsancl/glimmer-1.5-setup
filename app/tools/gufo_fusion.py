"""Optional HIP kernel and exact-output microbenchmark for Muse 1.5 GGUF."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from build_env import *

root = 'src/muse_glimmer/gguf/hip/'
kernel = """
// Local gfx1151 candidate. Each row stays on the same 256 threads as both
// original kernels. Preserve both reduction trees, rounding and epsilons.
__global__ void PostFfnNormKernel(const float* branch, const float* post_weight,
                                  float* residual, const float* ffn_weight,
                                  float* normalized, std::size_t width,
                                  float post_eps, float ffn_eps) {
  __shared__ double scratch[kRowThreads];
  const std::size_t off = blockIdx.x * width;
  double sum = 0.0;
  for (std::size_t i = threadIdx.x; i < width; i += blockDim.x) {
    const float x = branch[off+i];
    sum += static_cast<double>(x * x);
  }
  const double total = BlockSumDouble(sum, scratch);
  const float scale = 1.0F / sqrtf(static_cast<float>(total / static_cast<double>(width)) + post_eps);
  double next = 0.0;
  for (std::size_t i = threadIdx.x; i < width; i += blockDim.x) {
    const float value = residual[off+i] + __fmul_rn(branch[off+i] * scale, post_weight[i]);
    residual[off+i] = value;
    next += static_cast<double>(value * value);
  }
  // BlockSumDouble ends with a full block barrier before scratch is reused.
  const double norm = BlockSumDouble(next, scratch);
  const float inv = 1.0F / sqrtf(static_cast<float>(norm / static_cast<double>(width)) + ffn_eps);
  for (std::size_t i = threadIdx.x; i < width; i += blockDim.x)
    normalized[off+i] = (residual[off+i] * inv) * ffn_weight[i];
}
"""

prototype = """void PostFfnNorm(const float* branch, const float* post_weight,
                 float* residual, const float* ffn_weight, float* normalized,
                 std::size_t rows, std::size_t width, float post_eps,
                 float ffn_eps, hipStream_t stream)"""
launch = prototype + """ {
  if (!rows) return;
  PostFfnNormKernel<<<rows, kRowThreads, 0, stream>>>(
      branch, post_weight, residual, ffn_weight, normalized, width,
      post_eps, ffn_eps);
  CheckLaunch("post-attention residual and FFN norm");
}

"""
call = """    if (fuse_norm && !options.w4a8 && !options.stage_timers && !fast_chunk) {
      auto timed = profiler.Time(S::kNorms);
      gguf_ops::PostFfnNorm(F(branch), m.Get(GgufRole::kPostAttnNorm, L).f32(),
                           F(x), m.Get(GgufRole::kFfnNorm, L).f32(),
                           F(norm), rows, H(), post, t.rms_eps, stream);
    } else {
"""
setting = """  const bool fuse_norm = [] {
    const char* value = std::getenv("GUFO_MUSE_FUSE_NORM");
    return value && value[0] == '1' && value[1] == 0;
  }();
"""

def add_candidate(original,edit):
    path = root+'gguf_ops.hpp'
    text = original(path)
    assert text.count('void PostNormAdd(')==1
    edit(path,text.replace('void PostNormAdd(',prototype+';\n\nvoid PostNormAdd('))
    path = root+'gguf_ops.hip'
    text = original(path)
    pos = text.index('constexpr unsigned kHeadThreads')
    text = text[:pos]+kernel+'\n'+text[pos:]
    edit(path,text.replace('void PostNormAdd(',launch+'void PostNormAdd('))
    path = root+'gguf_engine_hip.hip'
    text = original(path).replace('#include <cstdio>','#include <cstdio>\n#include <cstdlib>')
    text = text.replace('  bool uniform_q4 = false;',setting+'  bool uniform_q4 = false;')
    start = text.index('    {\n',text.index('// :141-150 post-attention norm'))
    end = text.index('    const auto& ffn_gate',start)
    old = text[start:end]
    assert old.count('InputNorm(')==1 and old.count('PostNormAdd(')==1
    edit(path,text[:start]+call+''.join('  '+s for s in old.splitlines(True))+'    }\n'+text[end:])

def benchmark():
    # Compile both paths directly from the same revision and use random rows.
    original = (ext/root/'gguf_ops.hip').read_text('utf8')
    section = original[original.index('__device__ double BlockSumDouble'):original.index('// One sub-block')]
    section += original[original.index('template<bool AddResidual'):original.index('constexpr unsigned kHeadThreads')]
    assert kernel in section
    code = r"""
#pragma clang fp contract(off)
#include <hip/hip_runtime.h>
#include <cstdio>
#include <random>
#include <vector>
#include <cstring>
constexpr unsigned kRowThreads=256;
""" + section + r"""
static void check(hipError_t code) {
  if(code!=hipSuccess){fprintf(stderr,"HIP: %s\n",hipGetErrorString(code));std::exit(3);}
}
int main(){
  hipDeviceProp_t props{};
  check(hipGetDeviceProperties(&props,0));
  if(std::strncmp(props.gcnArchName,"gfx1151",7)!=0) return 5;
  printf("device=%s\n",props.gcnArchName);
  hipStream_t stream;
  check(hipStreamCreateWithFlags(&stream,hipStreamNonBlocking));
  std::mt19937 gen(117);
  std::uniform_real_distribution<float> sample(-2.f,2.f);
  constexpr int width=6656;
  for (unsigned n: {1u,4u,5u,8u,9u,16u,64u}) {
    size_t count=width*n, bytes=count*sizeof(float);
    std::vector<float> data(7*count), a(2*count), b(2*count);
    for (auto& f:data) f=sample(gen);
    float* src=nullptr;
    check(hipMalloc(&src,7*bytes));
    check(hipMemcpy(src,data.data(),7*bytes,hipMemcpyHostToDevice));
    float *post=src+count,*ffn=post+count,*x=ffn+count,*out=x+count,*y=out+count,*out2=y+count;
    auto run=[&](bool fused) {
      if (fused)
        PostFfnNormKernel<<<n,256,0,stream>>>(src,post,y,ffn,out2,width,1.e-8f,1.e-5f);
      else {
        RmsNormKernel<true><<<n,256,0,stream>>>(src,post,x,width,1.e-8f,nullptr,0);
        RmsNormKernel<false><<<n,256,0,stream>>>(x,ffn,out,width,1.e-5f,nullptr,0);
      }
    };
    auto compare=[&](){
      check(hipStreamSynchronize(stream));
      check(hipMemcpy(a.data(),x,2*bytes,hipMemcpyDeviceToHost));
      check(hipMemcpy(b.data(),y,2*bytes,hipMemcpyDeviceToHost));
      if (std::memcmp(a.data(),b.data(),2*bytes)!=0) {
        fprintf(stderr,"mismatch rows=%u\n",n);std::exit(4);
      }
    };
    check(hipMemcpyAsync(y,x,bytes,hipMemcpyDeviceToDevice,stream));
    run(false);run(true);compare();
    hipEvent_t first,last;
    check(hipEventCreate(&first));check(hipEventCreate(&last));
    for (int j=0;j<25;j++){run(true);run(false);}
    printf("rows=%u",n);
    for (int trial=0;trial<8;trial++){
      bool fused = (trial%4==1 || trial%4==2);
      check(hipEventRecord(first,stream));
      for (int j=0;j<200;j++) run(fused);
      check(hipEventRecord(last,stream));
      check(hipEventSynchronize(last));
      float elapsed;
      check(hipEventElapsedTime(&elapsed,first,last));
      printf(" %s_us=%.4f",fused?"fused":"base",elapsed*5.0f);
    }
    compare();
    puts(" bit_exact=1");
    check(hipEventDestroy(first));check(hipEventDestroy(last));check(hipFree(src));
  }
  check(hipStreamDestroy(stream));
}
"""
    d = tmp/'gufo-build'
    src, obj, binary = [d/('norm_test.'+suffix) for suffix in ('hip','obj','exe')]
    src.write_text(code,'utf8')
    compile_command = next(r['command'] for r in read(d/'compile_commands.json') if r['file'].endswith('/gguf_ops.hip'))
    args = compile_command.split(' -o ')[0].split()+['-o',obj,'-c','--',src]
    invoke('gufo-norm-compile',args,d,timeout=100)
    invoke('gufo-norm-link',[binvc/'link.exe', '/NOLOGO','/OUT:'+str(binary),obj,kit/'lib/amdhip64.lib'],d,timeout=50)
    invoke('gufo-norm-test',[binary],d,timeout=45)

if __name__=='__main__':
    benchmark()
