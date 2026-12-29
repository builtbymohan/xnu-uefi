// Chenfeng GPU coverage probe: every feasible Metal/IOSurface/framebuffer
// method we can reach from userspace, one JSON line per check:
//   PROBE {"test":"pixelformat.MTLPixelFormatRGBA8Unorm","ok":true,"reason":"..."}
// Companion to main.m (gputest scenes, 43/45) — this file does not touch it.
// Usage: gputest-probe [prefix]   e.g. pixelformat. / exercise.blit. / iosurface.
//   A prefix runs only matching checks (crash isolation: rerun the section,
//   then the single check, to name the call that aborts the process).
// Pixel-format table is generated from the SDK header by build-probe.sh
// (probe-formats.inc) so the denominator tracks the SDK, not a hand list.
// ok semantics: creation/query/exercise succeeded; for feature-support
// queries ok = feature present (reason carries the value either way);
// for property reads ok = readable (reason carries the value).
#import <Metal/Metal.h>
#import <Foundation/Foundation.h>
#import <IOSurface/IOSurfaceRef.h>
#import <objc/runtime.h>
#import <objc/message.h>
#import <CoreGraphics/CoreGraphics.h>
typedef mach_port_t io_object_t;
typedef io_object_t io_iterator_t;
typedef io_object_t io_registry_entry_t;
#include <stdint.h>
#include <string.h>
#include <dlfcn.h>
#include <mach/mach.h>
#include <sys/sysctl.h>

static id<MTLDevice> D;
static id<MTLCommandQueue> Q;
static NSString *FILTER;
static int PASSN, FAILN;

static NSString *esc(NSString *s) {
  if (!s) return @"";
  s = [s stringByReplacingOccurrencesOfString:@"\\" withString:@"/"];
  s = [s stringByReplacingOccurrencesOfString:@"\"" withString:@"'"];
  s = [s stringByReplacingOccurrencesOfString:@"\n" withString:@" "];
  if (s.length > 220) s = [s substringToIndex:220];
  return s;
}
static void emit(NSString *name, BOOL ok, NSString *reason) {
  if (FILTER && ![name hasPrefix:FILTER]) return;
  if (ok) PASSN++; else FAILN++;
  printf("PROBE {\"test\":\"%s\",\"ok\":%s,\"reason\":\"%s\"}\n",
         name.UTF8String, ok ? "true" : "false", esc(reason).UTF8String);
  fflush(stdout);
}
// One check: block returns ok and may set *reason. ObjC exceptions (e.g.
// unrecognized selector on the Arcturus device) become a FAIL line, not a crash.
static void check(NSString *name, BOOL (^b)(NSString **reason)) {
  if (FILTER && ![name hasPrefix:FILTER]) return;
  @try {
    NSString *r = @"";
    BOOL ok = b(&r);
    emit(name, ok, r);
  } @catch (NSException *e) {
    emit(name, NO, [NSString stringWithFormat:@"exception %@ %@", e.name, e.reason ?: @""]);
  }
}
static BOOL section(NSString *prefix) {
  return !FILTER || [prefix hasPrefix:FILTER] || [FILTER hasPrefix:prefix];
}
static BOOL waitCB(id<MTLCommandBuffer> cb) {
  dispatch_semaphore_t s = dispatch_semaphore_create(0);
  [cb addCompletedHandler:^(id<MTLCommandBuffer> b) { dispatch_semaphore_signal(s); }];
  [cb commit];
  return dispatch_semaphore_wait(s, dispatch_time(DISPATCH_TIME_NOW, 6 * NSEC_PER_SEC)) == 0;
}
static id<MTLTexture> makeTex(MTLPixelFormat f, NSUInteger w, NSUInteger h, MTLTextureUsage u) {
  MTLTextureDescriptor *td = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:f width:w height:h mipmapped:NO];
  td.usage = u; td.storageMode = MTLStorageModeShared;
  return [D newTextureWithDescriptor:td];
}
static id<MTLTexture> makeRT(NSUInteger w, NSUInteger h) {
  return makeTex(MTLPixelFormatRGBA8Unorm, w, h,
                 MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead | MTLTextureUsageShaderWrite);
}
static MTLRenderPassDescriptor *passFor(id<MTLTexture> t) {
  MTLRenderPassDescriptor *rp = [MTLRenderPassDescriptor renderPassDescriptor];
  rp.colorAttachments[0].texture = t;
  rp.colorAttachments[0].loadAction = MTLLoadActionClear;
  rp.colorAttachments[0].clearColor = MTLClearColorMake(0, 0, 0, 1);
  rp.colorAttachments[0].storeAction = MTLStoreActionStore;
  return rp;
}

static NSString *SHADER =
  @"#include <metal_stdlib>\nusing namespace metal;\n"
  "struct V{float4 p[[position]];float2 uv;};\n"
  "vertex V vmain(uint id[[vertex_id]]){V o;float2 p=float2((id<<1)&2,id&2);o.uv=p;o.p=float4(p*2-1,0,1);return o;}\n"
  "vertex V vbuf(constant float2*pos[[buffer(0)]],uint id[[vertex_id]]){V o;o.p=float4(pos[id],0,1);o.uv=pos[id]*0.5+0.5;return o;}\n"
  "fragment float4 fmain(V in[[stage_in]]){return float4(in.uv,0.5,1);}\n"
  "fragment float4 ftex(V in[[stage_in]],texture2d<float> t[[texture(0)]],sampler s[[sampler(0)]]){return t.sample(s,in.uv);}\n"
  "fragment float4 fbuf(V in[[stage_in]],constant float4&c[[buffer(0)]]){return c;}\n"
  "kernel void kfill(device uint*o[[buffer(0)]],uint i[[thread_position_in_grid]]){o[i]=i*3+1;}\n"
  "kernel void ktex(texture2d<float,access::write> o[[texture(0)]],uint2 p[[thread_position_in_grid]]){o.write(float4(0,1,0,1),p);}\n"
  "constant bool kflag [[function_constant(0)]];\n"
  "kernel void kconst(device uint*o[[buffer(0)]],uint i[[thread_position_in_grid]]){o[i]=kflag?7:9;}\n";

static id<MTLLibrary> LIB;
static id<MTLRenderPipelineState> RPS;
static id<MTLComputePipelineState> CPS;
static id<MTLBuffer> BUF, BUF2;
static id<MTLTexture> TEX, RT;
static id<MTLSamplerState> SAMP;
static id<MTLHeap> HEAP;
static id<MTLEvent> EV;
static id<MTLSharedEvent> SEV;
static id<MTLDepthStencilState> DSS;
static id<MTLFence> FENCE;
static id<MTLIndirectCommandBuffer> ICB;

static void setup(void) {
  Q = [D newCommandQueue];
  NSError *e = nil;
  LIB = [D newLibraryWithSource:SHADER options:nil error:&e];
  if (LIB) {
    MTLRenderPipelineDescriptor *pd = [MTLRenderPipelineDescriptor new];
    pd.vertexFunction = [LIB newFunctionWithName:@"vmain"];
    pd.fragmentFunction = [LIB newFunctionWithName:@"fmain"];
    pd.colorAttachments[0].pixelFormat = MTLPixelFormatRGBA8Unorm;
    RPS = [D newRenderPipelineStateWithDescriptor:pd error:&e];
    CPS = [D newComputePipelineStateWithFunction:[LIB newFunctionWithName:@"kfill"] error:&e];
  }
  BUF = [D newBufferWithLength:4096 options:MTLResourceStorageModeShared];
  BUF2 = [D newBufferWithLength:4096 options:MTLResourceStorageModeShared];
  TEX = makeTex(MTLPixelFormatRGBA8Unorm, 64, 64, MTLTextureUsageShaderRead | MTLTextureUsageShaderWrite);
  RT = makeRT(64, 64);
  MTLSamplerDescriptor *sd = [MTLSamplerDescriptor new];
  sd.minFilter = MTLSamplerMinMagFilterLinear; sd.magFilter = MTLSamplerMinMagFilterLinear;
  SAMP = [D newSamplerStateWithDescriptor:sd];
  MTLHeapDescriptor *hd = [MTLHeapDescriptor new];
  hd.size = 1 << 20; hd.storageMode = MTLStorageModeShared;
  HEAP = [D newHeapWithDescriptor:hd];
  EV = [D newEvent];
  SEV = [D newSharedEvent];
  MTLDepthStencilDescriptor *dsd = [MTLDepthStencilDescriptor new];
  dsd.depthCompareFunction = MTLCompareFunctionLessEqual; dsd.depthWriteEnabled = YES;
  DSS = [D newDepthStencilStateWithDescriptor:dsd];
  FENCE = [D newFence];
  MTLIndirectCommandBufferDescriptor *icd = [MTLIndirectCommandBufferDescriptor new];
  icd.commandTypes = MTLIndirectCommandTypeDraw | MTLIndirectCommandTypeDrawIndexed |
                     MTLIndirectCommandTypeConcurrentDispatch | MTLIndirectCommandTypeDrawPatches;
  icd.inheritBuffers = NO; icd.inheritPipelineState = NO;
  icd.maxVertexBufferBindCount = 4; icd.maxFragmentBufferBindCount = 4; icd.maxKernelBufferBindCount = 4;
  ICB = [D newIndirectCommandBufferWithDescriptor:icd maxCommandCount:4 options:MTLResourceStorageModeShared];
}

// ---------------------------------------------------------------- device
static void deviceChecks(void) {
  if (!section(@"device.")) return;
  check(@"device.create", ^BOOL(NSString **r) { *r = D.name ?: @"nil name"; return D != nil; });
  check(@"device.name", ^BOOL(NSString **r) { *r = D.name ?: @""; return D.name.length > 0; });
  check(@"device.registryID", ^BOOL(NSString **r) { *r = [NSString stringWithFormat:@"%llu", D.registryID]; return YES; });
  check(@"device.architecture", ^BOOL(NSString **r) {
    id a = [D respondsToSelector:@selector(architecture)] ? D.architecture : nil;
    *r = a ? [NSString stringWithFormat:@"%@", [a name]] : @"no architecture";
    return a != nil; });
  check(@"device.maxThreadsPerThreadgroup", ^BOOL(NSString **r) {
    MTLSize s = D.maxThreadsPerThreadgroup;
    *r = [NSString stringWithFormat:@"%lux%lux%lu", (unsigned long)s.width, (unsigned long)s.height, (unsigned long)s.depth];
    return s.width > 0; });
  check(@"device.hasUnifiedMemory", ^BOOL(NSString **r) { *r = D.hasUnifiedMemory ? @"true" : @"false"; return YES; });
  check(@"device.recommendedMaxWorkingSetSize", ^BOOL(NSString **r) {
    *r = [NSString stringWithFormat:@"%llu", D.recommendedMaxWorkingSetSize]; return D.recommendedMaxWorkingSetSize > 0; });
  check(@"device.readWriteTextureSupport", ^BOOL(NSString **r) {
    *r = [NSString stringWithFormat:@"tier=%lu", (unsigned long)D.readWriteTextureSupport];
    return D.readWriteTextureSupport != MTLReadWriteTextureTierNone; });
  check(@"device.argumentBuffersSupport", ^BOOL(NSString **r) {
    *r = [NSString stringWithFormat:@"tier=%lu", (unsigned long)D.argumentBuffersSupport];
    return D.argumentBuffersSupport >= MTLArgumentBuffersTier1; });
  check(@"device.rasterOrderGroupsSupported", ^BOOL(NSString **r) {
    *r = D.rasterOrderGroupsSupported ? @"true" : @"false"; return D.rasterOrderGroupsSupported; });
  check(@"device.supports32BitFloatFiltering", ^BOOL(NSString **r) {
    *r = D.supports32BitFloatFiltering ? @"true" : @"false"; return D.supports32BitFloatFiltering; });
  check(@"device.supports32BitMSAA", ^BOOL(NSString **r) {
    *r = D.supports32BitMSAA ? @"true" : @"false"; return D.supports32BitMSAA; });
  check(@"device.supportsQueryTextureLOD", ^BOOL(NSString **r) {
    *r = D.supportsQueryTextureLOD ? @"true" : @"false"; return D.supportsQueryTextureLOD; });
  check(@"device.supportsBCTextureCompression", ^BOOL(NSString **r) {
    BOOL v = [D respondsToSelector:@selector(supportsBCTextureCompression)] && D.supportsBCTextureCompression;
    *r = v ? @"true" : @"false"; return v; });
  check(@"device.supportsPullModelInterpolation", ^BOOL(NSString **r) {
    *r = D.supportsPullModelInterpolation ? @"true" : @"false"; return D.supportsPullModelInterpolation; });
  check(@"device.supportsShaderBarycentricCoordinates", ^BOOL(NSString **r) {
    *r = D.supportsShaderBarycentricCoordinates ? @"true" : @"false"; return D.supportsShaderBarycentricCoordinates; });
  check(@"device.currentAllocatedSize", ^BOOL(NSString **r) {
    *r = [NSString stringWithFormat:@"%lu", (unsigned long)D.currentAllocatedSize]; return YES; });
  check(@"device.maxThreadgroupMemoryLength", ^BOOL(NSString **r) {
    *r = [NSString stringWithFormat:@"%lu", (unsigned long)D.maxThreadgroupMemoryLength];
    return D.maxThreadgroupMemoryLength > 0; });
  check(@"device.maxArgumentBufferSamplerCount", ^BOOL(NSString **r) {
    *r = [NSString stringWithFormat:@"%lu", (unsigned long)D.maxArgumentBufferSamplerCount];
    return D.maxArgumentBufferSamplerCount > 0; });
  check(@"device.programmableSamplePositionsSupported", ^BOOL(NSString **r) {
    *r = D.programmableSamplePositionsSupported ? @"true" : @"false";
    return D.programmableSamplePositionsSupported; });
  check(@"device.sparseTileSizeInBytes", ^BOOL(NSString **r) {
    *r = [NSString stringWithFormat:@"%lu", (unsigned long)D.sparseTileSizeInBytes];
    return D.sparseTileSizeInBytes > 0; });
  check(@"device.maxBufferLength", ^BOOL(NSString **r) {
    *r = [NSString stringWithFormat:@"%lu", (unsigned long)D.maxBufferLength]; return D.maxBufferLength > 0; });
  check(@"device.counterSets", ^BOOL(NSString **r) {
    NSArray *cs = D.counterSets;
    NSMutableArray *names = [NSMutableArray array];
    for (id c in cs) [names addObject:[c name] ?: @"?"];
    *r = [NSString stringWithFormat:@"count=%lu %@", (unsigned long)cs.count, [names componentsJoinedByString:@","]];
    return cs.count > 0; });
  check(@"device.supportsDynamicLibraries", ^BOOL(NSString **r) {
    *r = D.supportsDynamicLibraries ? @"true" : @"false"; return D.supportsDynamicLibraries; });
  check(@"device.supportsRenderDynamicLibraries", ^BOOL(NSString **r) {
    *r = D.supportsRenderDynamicLibraries ? @"true" : @"false"; return D.supportsRenderDynamicLibraries; });
  check(@"device.supportsRaytracing", ^BOOL(NSString **r) {
    *r = D.supportsRaytracing ? @"true" : @"false"; return D.supportsRaytracing; });
  check(@"device.supportsRaytracingFromRender", ^BOOL(NSString **r) {
    BOOL v = [D respondsToSelector:@selector(supportsRaytracingFromRender)] && D.supportsRaytracingFromRender;
    *r = v ? @"true" : @"false"; return v; });
  check(@"device.supportsFunctionPointers", ^BOOL(NSString **r) {
    *r = D.supportsFunctionPointers ? @"true" : @"false"; return D.supportsFunctionPointers; });
  check(@"device.supportsFunctionPointersFromRender", ^BOOL(NSString **r) {
    *r = D.supportsFunctionPointersFromRender ? @"true" : @"false"; return D.supportsFunctionPointersFromRender; });
  check(@"device.supportsPlacementSparse", ^BOOL(NSString **r) {
    BOOL v = [D respondsToSelector:@selector(supportsPlacementSparse)] &&
             [(id)D supportsPlacementSparse];
    *r = v ? @"true" : @"false"; return v; });
  // GPU families: Apple1..9, Common1..3, Mac1/2, Metal3
  struct { const char *n; MTLGPUFamily f; } fams[] = {
    {"Apple1", MTLGPUFamilyApple1}, {"Apple2", MTLGPUFamilyApple2}, {"Apple3", MTLGPUFamilyApple3},
    {"Apple4", MTLGPUFamilyApple4}, {"Apple5", MTLGPUFamilyApple5}, {"Apple6", MTLGPUFamilyApple6},
    {"Apple7", MTLGPUFamilyApple7}, {"Apple8", MTLGPUFamilyApple8}, {"Apple9", MTLGPUFamilyApple9},
    {"Common1", MTLGPUFamilyCommon1}, {"Common2", MTLGPUFamilyCommon2}, {"Common3", MTLGPUFamilyCommon3},
    {"Mac1", MTLGPUFamilyMac1}, {"Mac2", MTLGPUFamilyMac2}, {"Metal3", MTLGPUFamilyMetal3}};
  for (int i = 0; i < 15; i++) {
    MTLGPUFamily f = fams[i].f;
    check([NSString stringWithFormat:@"device.supportsFamily.%s", fams[i].n], ^BOOL(NSString **r) {
      BOOL v = [D supportsFamily:f]; *r = v ? @"true" : @"false"; return v; });
  }
  int counts[] = {1, 2, 4, 8, 16, 32};
  for (int i = 0; i < 6; i++) {
    NSUInteger c = counts[i];
    check([NSString stringWithFormat:@"device.supportsTextureSampleCount.%lu", (unsigned long)c],
          ^BOOL(NSString **r) { BOOL v = [D supportsTextureSampleCount:c];
            *r = v ? @"true" : @"false"; return v; });
  }
  check(@"device.supportsVertexAmplificationCount.1", ^BOOL(NSString **r) {
    BOOL v = [D supportsVertexAmplificationCount:1]; *r = v ? @"true" : @"false"; return v; });
  check(@"device.supportsVertexAmplificationCount.2", ^BOOL(NSString **r) {
    BOOL v = [D supportsVertexAmplificationCount:2]; *r = v ? @"true" : @"false"; return v; });
  check(@"device.heapBufferSizeAndAlign", ^BOOL(NSString **r) {
    MTLSizeAndAlign sa = [D heapBufferSizeAndAlignWithLength:4096 options:MTLResourceStorageModeShared];
    *r = [NSString stringWithFormat:@"size=%lu align=%lu", (unsigned long)sa.size, (unsigned long)sa.align];
    return sa.size >= 4096; });
  check(@"device.heapTextureSizeAndAlign", ^BOOL(NSString **r) {
    MTLTextureDescriptor *td = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA8Unorm width:64 height:64 mipmapped:NO];
    MTLSizeAndAlign sa = [D heapTextureSizeAndAlignWithDescriptor:td];
    *r = [NSString stringWithFormat:@"size=%lu align=%lu", (unsigned long)sa.size, (unsigned long)sa.align];
    return sa.size > 0; });
  check(@"device.sparseTileSize", ^BOOL(NSString **r) {
    MTLSize s = [D sparseTileSizeWithTextureType:MTLTextureType2D pixelFormat:MTLPixelFormatRGBA8Unorm sampleCount:1];
    *r = [NSString stringWithFormat:@"%lux%lux%lu", (unsigned long)s.width, (unsigned long)s.height, (unsigned long)s.depth];
    return s.width > 0; });
  check(@"device.getDefaultSamplePositions", ^BOOL(NSString **r) {
    // count must be a supported sample count or Metal asserts/aborts;
    // this device reports 1 and 2 supported, 4 not (MSAA4 render still works)
    MTLSamplePosition pos[4] = {{0,0},{0,0},{0,0},{0,0}};
    NSUInteger cnt = [D supportsTextureSampleCount:4] ? 4 : 2;
    [D getDefaultSamplePositions:pos count:cnt];
    *r = [NSString stringWithFormat:@"%.2f,%.2f %.2f,%.2f", pos[0].x, pos[0].y, pos[1].x, pos[1].y];
    return YES; });
  check(@"device.accelerationStructureSizes", ^BOOL(NSString **r) {
    MTLAccelerationStructureDescriptor *ad = [MTLPrimitiveAccelerationStructureDescriptor descriptor];
    MTLAccelerationStructureSizes s = [D accelerationStructureSizesWithDescriptor:ad];
    *r = [NSString stringWithFormat:@"accel=%lu buildScratch=%lu refitScratch=%lu",
          (unsigned long)s.accelerationStructureSize, (unsigned long)s.buildScratchBufferSize,
          (unsigned long)s.refitScratchBufferSize];
    return s.accelerationStructureSize > 0; });
  check(@"device.MTLCopyAllDevices", ^BOOL(NSString **r) {
    NSArray *all = MTLCopyAllDevices();
    *r = [NSString stringWithFormat:@"count=%lu", (unsigned long)all.count];
    return all.count > 0; });
  check(@"device.captureManager", ^BOOL(NSString **r) {
    id cm = [MTLCaptureManager sharedCaptureManager];
    *r = [NSString stringWithFormat:@"mgr=%@ capturing=%d", cm ? @"yes" : @"no",
          cm ? (int)[cm isCapturing] : -1];
    return cm != nil; });
}

// ----------------------------------------------------------- pixel formats
#include "probe-formats.inc" // static const struct {const char*n; NSUInteger v;} FORMATS[]; FORMATS_N
static void pixelFormatChecks(void) {
  if (!section(@"pixelformat.")) return;
  for (int i = 0; i < FORMATS_N; i++) {
    NSString *name = [NSString stringWithFormat:@"pixelformat.%s", FORMATS[i].n];
    if (FILTER && ![name hasPrefix:FILTER]) continue;
    MTLPixelFormat f = (MTLPixelFormat)FORMATS[i].v;
    int unavailable = FORMATS[i].unavailable_ios;
    check(name, ^BOOL(NSString **r) {
      if (unavailable) {
        // e.g. Depth24Unorm_Stencil8 (255): API_UNAVAILABLE(ios); attempting
        // creation aborts inside MTLDebugValidateMTLPixelFormat (verified
        // 2026-12-29, EXIT=134) instead of returning nil.
        *r = @"API_UNAVAILABLE(ios) in SDK; creation aborts in Metal validation, not attempted";
        return NO;
      }
      // Try usage/storage combos in order; compressed/depth formats reject
      // some combos on real Metal too, so any successful creation counts.
      struct { MTLTextureUsage u; MTLStorageMode s; const char *tag; } tries[] = {
        {MTLTextureUsageShaderRead | MTLTextureUsageShaderWrite | MTLTextureUsageRenderTarget, MTLStorageModeShared, "sr+sw+rt/shared"},
        {MTLTextureUsageShaderRead, MTLStorageModeShared, "sr/shared"},
        {MTLTextureUsageRenderTarget, MTLStorageModePrivate, "rt/private"},
        {MTLTextureUsageShaderRead, MTLStorageModePrivate, "sr/private"},
        {MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead, MTLStorageModeMemoryless, "rt+sr/memoryless"},
        {MTLTextureUsagePixelFormatView | MTLTextureUsageShaderRead, MTLStorageModeShared, "view+sr/shared"},
      };
      for (int t = 0; t < 6; t++) {
        @try {
          MTLTextureDescriptor *td = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:f width:64 height:64 mipmapped:NO];
          td.usage = tries[t].u; td.storageMode = tries[t].s;
          id<MTLTexture> tex = [D newTextureWithDescriptor:td];
          if (tex) {
            *r = [NSString stringWithFormat:@"created %s fmt=%lu %lux%lu", tries[t].tag,
                  (unsigned long)tex.pixelFormat, (unsigned long)tex.width, (unsigned long)tex.height];
            return f != MTLPixelFormatInvalid;
          }
        } @catch (NSException *e) {
          *r = [NSString stringWithFormat:@"exception %s %@", tries[t].tag, e.reason ?: e.name];
          // keep trying other combos
        }
      }
      if (f == MTLPixelFormatInvalid) { *r = @"invalid correctly rejected"; return YES; }
      if (!*r || [*r length] == 0) *r = @"all usage/storage combos returned nil";
      return NO;
    });
  }
}

// --------------------------------------------------------- queue / cmdbuf
static void queueChecks(void) {
  if (!section(@"queue.") && !section(@"cb.")) return;
  check(@"queue.newCommandQueue", ^BOOL(NSString **r) {
    id<MTLCommandQueue> q = [D newCommandQueue]; *r = q ? @"created" : @"nil"; return q != nil; });
  check(@"queue.newCommandQueueWithMaxCommandBufferCount", ^BOOL(NSString **r) {
    id<MTLCommandQueue> q = [D newCommandQueueWithMaxCommandBufferCount:8];
    *r = q ? @"created" : @"nil"; return q != nil; });
  check(@"queue.label", ^BOOL(NSString **r) {
    Q.label = @"probe-queue"; *r = Q.label ?: @""; return [Q.label isEqualToString:@"probe-queue"]; });
  check(@"queue.device", ^BOOL(NSString **r) { *r = Q.device.name ?: @""; return Q.device == D; });
  check(@"queue.commandBuffer", ^BOOL(NSString **r) {
    id<MTLCommandBuffer> cb = [Q commandBuffer]; *r = cb ? @"created" : @"nil"; return cb != nil; });
  check(@"queue.commandBufferWithDescriptor", ^BOOL(NSString **r) {
    MTLCommandBufferDescriptor *d = [MTLCommandBufferDescriptor new];
    d.errorOptions = MTLCommandBufferErrorOptionEncoderExecutionStatus;
    id<MTLCommandBuffer> cb = [Q commandBufferWithDescriptor:d];
    *r = cb ? @"created" : @"nil"; return cb != nil; });
  check(@"queue.commandBufferWithUnretainedReferences", ^BOOL(NSString **r) {
    id<MTLCommandBuffer> cb = [Q commandBufferWithUnretainedReferences];
    *r = cb ? @"created" : @"nil"; return cb != nil; });
  check(@"cb.empty_commit_wait", ^BOOL(NSString **r) {
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    BOOL ok = waitCB(cb);
    *r = [NSString stringWithFormat:@"status=%lu err=%@", (unsigned long)cb.status,
          cb.error.localizedDescription ?: @"-"];
    return ok && cb.status == MTLCommandBufferStatusCompleted && !cb.error; });
  check(@"cb.enqueue_commit", ^BOOL(NSString **r) {
    id<MTLCommandBuffer> cb = [Q commandBuffer]; [cb enqueue];
    BOOL ok = waitCB(cb); *r = ok ? @"completed" : @"timeout"; return ok; });
  check(@"cb.scheduled_completed_handlers", ^BOOL(NSString **r) {
    __block int sched = 0, done = 0;
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    [cb addScheduledHandler:^(id<MTLCommandBuffer> b) { sched = 1; }];
    [cb addCompletedHandler:^(id<MTLCommandBuffer> b) { done = 1; }];
    [cb commit]; [cb waitUntilCompleted];
    *r = [NSString stringWithFormat:@"scheduled=%d completed=%d", sched, done];
    return sched && done; });
  check(@"cb.waitUntilScheduled", ^BOOL(NSString **r) {
    id<MTLCommandBuffer> cb = [Q commandBuffer]; [cb commit]; [cb waitUntilScheduled];
    *r = [NSString stringWithFormat:@"status=%lu", (unsigned long)cb.status];
    [cb waitUntilCompleted]; return cb.status >= MTLCommandBufferStatusScheduled; });
  check(@"cb.label", ^BOOL(NSString **r) {
    id<MTLCommandBuffer> cb = [Q commandBuffer]; cb.label = @"probe-cb";
    *r = cb.label ?: @""; return [cb.label isEqualToString:@"probe-cb"]; });
  check(@"cb.kernelStartEndTime", ^BOOL(NSString **r) {
    id<MTLCommandBuffer> cb = [Q commandBuffer]; waitCB(cb);
    *r = [NSString stringWithFormat:@"kernel %.6f..%.6f gpu %.6f..%.6f",
          cb.kernelStartTime, cb.kernelEndTime, cb.GPUStartTime, cb.GPUEndTime];
    return YES; });
  check(@"cb.pushPopDebugGroup_signpost", ^BOOL(NSString **r) {
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    [cb pushDebugGroup:@"probe"];
    if ([cb respondsToSelector:@selector(insertDebugSignpost:)]) [(id)cb insertDebugSignpost:@"mark"];
    [cb popDebugGroup];
    BOOL ok = waitCB(cb); *r = ok ? @"completed" : @"timeout"; return ok; });
  check(@"cb.encodeWaitSignalEvent", ^BOOL(NSString **r) {
    if (!EV) { *r = @"no event"; return NO; }
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    [cb encodeWaitForEvent:EV value:0];
    [cb encodeSignalEvent:EV value:1];
    BOOL ok = waitCB(cb);
    id<MTLCommandBuffer> cb2 = [Q commandBuffer];
    [cb2 encodeWaitForEvent:EV value:1];
    BOOL ok2 = waitCB(cb2);
    *r = [NSString stringWithFormat:@"signal=%d wait=%d err=%@", ok, ok2,
          cb.error.localizedDescription ?: cb2.error.localizedDescription ?: @"-"];
    return ok && ok2 && !cb.error && !cb2.error; });
  check(@"cb.encodeWaitSignalSharedEvent", ^BOOL(NSString **r) {
    if (!SEV) { *r = @"no shared event"; return NO; }
    SEV.signaledValue = 0;
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    [cb encodeSignalEvent:SEV value:42];
    BOOL ok = waitCB(cb);
    *r = [NSString stringWithFormat:@"signaledValue=%llu", SEV.signaledValue];
    return ok && SEV.signaledValue >= 42; });
  check(@"cb.parallelRenderEncoder", ^BOOL(NSString **r) {
    id<MTLTexture> t = makeRT(64, 64);
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    id<MTLParallelRenderCommandEncoder> pe = [cb parallelRenderCommandEncoderWithDescriptor:passFor(t)];
    if (!pe) { *r = @"nil encoder"; return NO; }
    id<MTLRenderCommandEncoder> re = [pe renderCommandEncoder];
    if (RPS) { [re setRenderPipelineState:RPS]; [re drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3]; }
    [re endEncoding]; [pe endEncoding];
    BOOL ok = waitCB(cb);
    *r = [NSString stringWithFormat:@"ok=%d err=%@", ok, cb.error.localizedDescription ?: @"-"];
    return ok && !cb.error; });
  check(@"cb.resourceStateEncoder", ^BOOL(NSString **r) {
    if (![Q commandBuffer] || ![ [Q commandBuffer] respondsToSelector:@selector(resourceStateCommandEncoder)]) {
      *r = @"selector absent"; return NO; }
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    id enc = [(id)cb resourceStateCommandEncoder];
    if (!enc) { *r = @"nil encoder"; return NO; }
    [enc endEncoding]; BOOL ok = waitCB(cb);
    *r = ok ? @"completed" : @"timeout"; return ok; });
  check(@"cb.accelerationStructureEncoder", ^BOOL(NSString **r) {
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    id enc = [cb accelerationStructureCommandEncoder];
    if (!enc) { *r = @"nil encoder"; return NO; }
    [enc endEncoding]; BOOL ok = waitCB(cb);
    *r = ok ? @"completed" : @"timeout"; return ok; });
  check(@"cb.presentDrawable_responds", ^BOOL(NSString **r) {
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    BOOL a = [cb respondsToSelector:@selector(presentDrawable:)];
    BOOL b = [cb respondsToSelector:@selector(presentDrawable:atTime:)];
    BOOL c = [cb respondsToSelector:@selector(presentDrawable:afterMinimumDuration:)];
    *r = [NSString stringWithFormat:@"present=%d atTime=%d afterMin=%d (no drawable offscreen: exercise untestable)", a, b, c];
    return a && b && c; });
}

// ----------------------------------------------------------------- buffer
static void bufferChecks(void) {
  if (!section(@"buffer.")) return;
  struct { const char *n; MTLResourceOptions o; } modes[] = {
    {"shared", MTLResourceStorageModeShared}, {"private", MTLResourceStorageModePrivate},
    {"memoryless", MTLResourceStorageModeMemoryless},
    {"shared_cpuCacheWriteCombined", MTLResourceStorageModeShared | MTLResourceCPUCacheModeWriteCombined},
    {"shared_hazardUntracked", MTLResourceStorageModeShared | MTLResourceHazardTrackingModeUntracked}};
  for (int i = 0; i < 5; i++) {
    MTLResourceOptions o = modes[i].o;
    check([NSString stringWithFormat:@"buffer.create.%s", modes[i].n], ^BOOL(NSString **r) {
      id<MTLBuffer> b = [D newBufferWithLength:4096 options:o];
      *r = b ? [NSString stringWithFormat:@"len=%lu storage=%lu", (unsigned long)b.length, (unsigned long)b.storageMode] : @"nil";
      return b != nil && b.length >= 4096; });
  }
  check(@"buffer.create.withBytes", ^BOOL(NSString **r) {
    uint32_t v[4] = {1, 2, 3, 4};
    id<MTLBuffer> b = [D newBufferWithBytes:v length:sizeof(v) options:MTLResourceStorageModeShared];
    *r = b ? [NSString stringWithFormat:@"v=%u,%u", ((uint32_t *)b.contents)[0], ((uint32_t *)b.contents)[3]] : @"nil";
    return b && ((uint32_t *)b.contents)[3] == 4; });
  check(@"buffer.create.withBytesNoCopy", ^BOOL(NSString **r) {
    void *p = NULL;
    if (posix_memalign(&p, 16384, 16384) != 0) { *r = @"memalign failed"; return NO; }
    memset(p, 0x5a, 16384);
    id<MTLBuffer> b = [D newBufferWithBytesNoCopy:p length:16384 options:MTLResourceStorageModeShared deallocator:nil];
    *r = b ? @"created" : @"nil (page-aligned no-copy rejected)";
    if (!b) free(p);
    return b != nil; });
  check(@"buffer.contents_write_read", ^BOOL(NSString **r) {
    uint32_t *v = BUF.contents; v[0] = 0xcafef00d;
    *r = [NSString stringWithFormat:@"v0=%x", v[0]]; return v[0] == 0xcafef00d; });
  check(@"buffer.didModifyRange", ^BOOL(NSString **r) {
    BOOL resp = [BUF respondsToSelector:@selector(didModifyRange:)];
    if (resp) ((void (*)(id, SEL, NSRange))objc_msgSend)(BUF, @selector(didModifyRange:), NSMakeRange(0, 64));
    *r = resp ? @"called" : @"selector absent (managed storage, macOS-only API)";
    return resp; });
  check(@"buffer.label", ^BOOL(NSString **r) {
    BUF.label = @"probe-buf"; *r = BUF.label ?: @""; return [BUF.label isEqualToString:@"probe-buf"]; });
  check(@"buffer.device_allocatedSize", ^BOOL(NSString **r) {
    *r = [NSString stringWithFormat:@"device=%@ allocated=%lu heap=%@",
          BUF.device.name, (unsigned long)BUF.allocatedSize, BUF.heap ? @"yes" : @"no"];
    return BUF.device == D; });
  check(@"buffer.makeAliasable_isAliasable", ^BOOL(NSString **r) {
    id<MTLBuffer> b = [D newBufferWithLength:4096 options:MTLResourceStorageModeShared];
    BOOL before = b.isAliasable; [b makeAliasable];
    *r = [NSString stringWithFormat:@"before=%d after=%d", before, b.isAliasable];
    return b.isAliasable; });
  check(@"buffer.setPurgeableState", ^BOOL(NSString **r) {
    id<MTLBuffer> b = [D newBufferWithLength:4096 options:MTLResourceStorageModeShared];
    MTLPurgeableState prev = [b setPurgeableState:MTLPurgeableStateVolatile];
    MTLPurgeableState prev2 = [b setPurgeableState:MTLPurgeableStateKeepCurrent];
    *r = [NSString stringWithFormat:@"prev=%lu prev2=%lu", (unsigned long)prev, (unsigned long)prev2];
    return YES; });
  check(@"buffer.newTextureView", ^BOOL(NSString **r) {
    MTLTextureDescriptor *td = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA8Unorm width:32 height:32 mipmapped:NO];
    td.usage = MTLTextureUsageShaderRead; td.storageMode = MTLStorageModeShared;
    id<MTLTexture> t = [BUF newTextureWithDescriptor:td offset:0 bytesPerRow:128];
    *r = t ? [NSString stringWithFormat:@"tex %lux%lu buffer=%@", (unsigned long)t.width,
              (unsigned long)t.height, t.buffer ? @"yes" : @"no"] : @"nil";
    return t != nil; });
  check(@"buffer.remoteStorageBuffer", ^BOOL(NSString **r) {
    id b = [BUF respondsToSelector:@selector(remoteStorageBuffer)] ? [BUF performSelector:@selector(remoteStorageBuffer)] : nil;
    *r = b ? @"present" : @"nil (correct: single GPU, no remote storage)";
    return YES; });
}

// ---------------------------------------------------------------- texture
static void textureChecks(void) {
  if (!section(@"texture.")) return;
  struct { const char *n; MTLTextureType t; NSUInteger w, h, d, arr, samples; } types[] = {
    {"1D", MTLTextureType1D, 64, 1, 1, 1, 1},
    {"1DArray", MTLTextureType1DArray, 64, 1, 1, 4, 1},
    {"2D", MTLTextureType2D, 64, 64, 1, 1, 1},
    {"2DArray", MTLTextureType2DArray, 64, 64, 1, 4, 1},
    {"2DMultisample", MTLTextureType2DMultisample, 64, 64, 1, 1, 4},
    {"Cube", MTLTextureTypeCube, 64, 64, 1, 1, 1},
    {"CubeArray", MTLTextureTypeCubeArray, 64, 64, 1, 2, 1},
    {"3D", MTLTextureType3D, 32, 32, 32, 1, 1},
    {"2DMultisampleArray", MTLTextureType2DMultisampleArray, 64, 64, 1, 2, 4},
    {"TextureBuffer", MTLTextureTypeTextureBuffer, 256, 1, 1, 1, 1}};
  for (int i = 0; i < 10; i++) {
    typeof(types[0]) tp = types[i];
    check([NSString stringWithFormat:@"texture.type.%s", tp.n], ^BOOL(NSString **r) {
      MTLTextureDescriptor *td = [MTLTextureDescriptor new];
      td.textureType = tp.t; td.pixelFormat = MTLPixelFormatRGBA8Unorm;
      td.width = tp.w; td.height = tp.h; td.depth = tp.d;
      td.arrayLength = tp.arr; td.sampleCount = tp.samples;
      td.usage = MTLTextureUsageShaderRead | MTLTextureUsageRenderTarget;
      td.storageMode = tp.samples > 1 ? MTLStorageModePrivate : MTLStorageModeShared;
      id<MTLTexture> t = [D newTextureWithDescriptor:td];
      *r = t ? [NSString stringWithFormat:@"type=%lu %lux%lux%lu arr=%lu samples=%lu",
                (unsigned long)t.textureType, (unsigned long)t.width, (unsigned long)t.height,
                (unsigned long)t.depth, (unsigned long)t.arrayLength, (unsigned long)t.sampleCount] : @"nil";
      return t != nil; });
  }
  check(@"texture.mipmapped", ^BOOL(NSString **r) {
    MTLTextureDescriptor *td = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA8Unorm width:64 height:64 mipmapped:YES];
    td.usage = MTLTextureUsageShaderRead; td.storageMode = MTLStorageModeShared;
    id<MTLTexture> t = [D newTextureWithDescriptor:td];
    *r = t ? [NSString stringWithFormat:@"mips=%lu", (unsigned long)t.mipmapLevelCount] : @"nil";
    return t && t.mipmapLevelCount == 7; });
  check(@"texture.replace_getBytes", ^BOOL(NSString **r) {
    uint8_t px[64 * 64 * 4]; memset(px, 0, sizeof(px));
    for (int i = 0; i < 64 * 64; i++) { px[i*4] = 10; px[i*4+1] = 20; px[i*4+2] = 30; px[i*4+3] = 255; }
    [TEX replaceRegion:MTLRegionMake2D(0, 0, 64, 64) mipmapLevel:0 withBytes:px bytesPerRow:256];
    uint8_t out[64 * 64 * 4]; memset(out, 0, sizeof(out));
    [TEX getBytes:out bytesPerRow:256 fromRegion:MTLRegionMake2D(0, 0, 64, 64) mipmapLevel:0];
    *r = [NSString stringWithFormat:@"px=%d,%d,%d,%d", out[0], out[1], out[2], out[3]];
    return out[0] == 10 && out[1] == 20 && out[2] == 30; });
  check(@"texture.replace_getBytes_slice", ^BOOL(NSString **r) {
    MTLTextureDescriptor *td = [MTLTextureDescriptor new];
    td.textureType = MTLTextureType2DArray; td.pixelFormat = MTLPixelFormatRGBA8Unorm;
    td.width = 16; td.height = 16; td.arrayLength = 4;
    td.usage = MTLTextureUsageShaderRead; td.storageMode = MTLStorageModeShared;
    id<MTLTexture> t = [D newTextureWithDescriptor:td];
    if (!t) { *r = @"array texture nil"; return NO; }
    uint8_t px[16 * 16 * 4]; memset(px, 77, sizeof(px));
    [t replaceRegion:MTLRegionMake2D(0, 0, 16, 16) mipmapLevel:0 slice:2 withBytes:px bytesPerRow:64 bytesPerImage:sizeof(px)];
    uint8_t out[16 * 16 * 4]; memset(out, 0, sizeof(out));
    [t getBytes:out bytesPerRow:64 bytesPerImage:sizeof(out) fromRegion:MTLRegionMake2D(0, 0, 16, 16) mipmapLevel:0 slice:2];
    *r = [NSString stringWithFormat:@"slice2 px=%d", out[0]];
    return out[0] == 77; });
  check(@"texture.newTextureView_pixelFormat", ^BOOL(NSString **r) {
    id<MTLTexture> v = [TEX newTextureViewWithPixelFormat:MTLPixelFormatBGRA8Unorm];
    *r = v ? [NSString stringWithFormat:@"view fmt=%lu parent=%@", (unsigned long)v.pixelFormat,
              v.parentTexture ? @"yes" : @"no"] : @"nil";
    return v != nil; });
  check(@"texture.newTextureView_levels_slices", ^BOOL(NSString **r) {
    MTLTextureDescriptor *td = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA8Unorm width:64 height:64 mipmapped:YES];
    td.usage = MTLTextureUsageShaderRead | MTLTextureUsagePixelFormatView; td.storageMode = MTLStorageModeShared;
    id<MTLTexture> t = [D newTextureWithDescriptor:td];
    if (!t) { *r = @"mip texture nil"; return NO; }
    id<MTLTexture> v = [t newTextureViewWithPixelFormat:MTLPixelFormatRGBA8Unorm
                                            textureType:MTLTextureType2D levels:NSMakeRange(1, 2) slices:NSMakeRange(0, 1)];
    *r = v ? [NSString stringWithFormat:@"view %lux%lu mips=%lu", (unsigned long)v.width,
              (unsigned long)v.height, (unsigned long)v.mipmapLevelCount] : @"nil";
    return v != nil; });
  check(@"texture.properties", ^BOOL(NSString **r) {
    *r = [NSString stringWithFormat:@"fmt=%lu usage=%lu storage=%lu cpuCache=%lu hazard=%lu alloc=%lu iosurface=%@",
          (unsigned long)TEX.pixelFormat, (unsigned long)TEX.usage, (unsigned long)TEX.storageMode,
          (unsigned long)TEX.cpuCacheMode, (unsigned long)TEX.hazardTrackingMode,
          (unsigned long)TEX.allocatedSize, TEX.iosurface ? @"yes" : @"no"];
    return TEX.allocatedSize > 0; });
  check(@"texture.label", ^BOOL(NSString **r) {
    TEX.label = @"probe-tex"; *r = TEX.label ?: @""; return [TEX.label isEqualToString:@"probe-tex"]; });
  check(@"texture.makeAliasable", ^BOOL(NSString **r) {
    id<MTLTexture> t = makeTex(MTLPixelFormatRGBA8Unorm, 64, 64, MTLTextureUsageShaderRead);
    [t makeAliasable];
    *r = [NSString stringWithFormat:@"aliasable=%d", t.isAliasable];
    return t.isAliasable; });
  check(@"texture.setPurgeableState", ^BOOL(NSString **r) {
    id<MTLTexture> t = makeTex(MTLPixelFormatRGBA8Unorm, 64, 64, MTLTextureUsageShaderRead);
    MTLPurgeableState p = [t setPurgeableState:MTLPurgeableStateVolatile];
    [t setPurgeableState:MTLPurgeableStateKeepCurrent];
    *r = [NSString stringWithFormat:@"prev=%lu", (unsigned long)p]; return YES; });
  check(@"texture.swizzle_view", ^BOOL(NSString **r) {
    if (![TEX respondsToSelector:@selector(newTextureViewWithPixelFormat:textureType:levels:slices:swizzle:)]) {
      *r = @"swizzle view selector absent"; return NO; }
    MTLTextureSwizzleChannels sw = MTLTextureSwizzleChannelsMake(
      MTLTextureSwizzleBlue, MTLTextureSwizzleGreen, MTLTextureSwizzleRed, MTLTextureSwizzleAlpha);
    id<MTLTexture> v = [TEX newTextureViewWithPixelFormat:MTLPixelFormatRGBA8Unorm
                                              textureType:MTLTextureType2D levels:NSMakeRange(0, 1)
                                                   slices:NSMakeRange(0, 1) swizzle:sw];
    *r = v ? @"swizzled view created" : @"nil";
    return v != nil; });
}

// ------------------------------------------------------------------- heap
static void heapChecks(void) {
  if (!section(@"heap.")) return;
  check(@"heap.create.automatic_shared", ^BOOL(NSString **r) {
    *r = HEAP ? [NSString stringWithFormat:@"size=%lu used=%lu storage=%lu type=%lu",
                 (unsigned long)HEAP.size, (unsigned long)HEAP.usedSize,
                 (unsigned long)HEAP.storageMode, (unsigned long)HEAP.type] : @"nil";
    return HEAP != nil; });
  check(@"heap.create.private", ^BOOL(NSString **r) {
    MTLHeapDescriptor *hd = [MTLHeapDescriptor new];
    hd.size = 1 << 20; hd.storageMode = MTLStorageModePrivate;
    id<MTLHeap> h = [D newHeapWithDescriptor:hd];
    *r = h ? @"created" : @"nil"; return h != nil; });
  check(@"heap.create.placement", ^BOOL(NSString **r) {
    MTLHeapDescriptor *hd = [MTLHeapDescriptor new];
    hd.size = 1 << 20; hd.storageMode = MTLStorageModeShared; hd.type = MTLHeapTypePlacement;
    id<MTLHeap> h = [D newHeapWithDescriptor:hd];
    *r = h ? [NSString stringWithFormat:@"created type=%lu", (unsigned long)h.type] : @"nil";
    return h != nil; });
  check(@"heap.create.sparse", ^BOOL(NSString **r) {
    MTLHeapDescriptor *hd = [MTLHeapDescriptor new];
    hd.size = 1 << 20; hd.storageMode = MTLStorageModePrivate; hd.type = MTLHeapTypeSparse;
    id<MTLHeap> h = [D newHeapWithDescriptor:hd];
    *r = h ? [NSString stringWithFormat:@"created type=%lu", (unsigned long)h.type] : @"nil";
    return h != nil; });
  check(@"heap.newBuffer", ^BOOL(NSString **r) {
    if (!HEAP) { *r = @"no heap"; return NO; }
    id<MTLBuffer> b = [HEAP newBufferWithLength:4096 options:MTLResourceStorageModeShared];
    *r = b ? [NSString stringWithFormat:@"heap=%@ offset=%lu used=%lu", b.heap ? @"yes" : @"no",
              (unsigned long)b.heapOffset, (unsigned long)HEAP.usedSize] : @"nil";
    return b != nil; });
  check(@"heap.newBuffer_offset_placement", ^BOOL(NSString **r) {
    MTLHeapDescriptor *hd = [MTLHeapDescriptor new];
    hd.size = 1 << 20; hd.storageMode = MTLStorageModeShared; hd.type = MTLHeapTypePlacement;
    id<MTLHeap> h = [D newHeapWithDescriptor:hd];
    if (!h) { *r = @"placement heap nil"; return NO; }
    if (![h respondsToSelector:@selector(newBufferWithLength:options:offset:)]) {
      *r = @"offset selector absent"; return NO; }
    id<MTLBuffer> b = [h newBufferWithLength:4096 options:MTLResourceStorageModeShared offset:65536];
    *r = b ? [NSString stringWithFormat:@"offset=%lu", (unsigned long)b.heapOffset] : @"nil";
    return b && b.heapOffset == 65536; });
  check(@"heap.newTexture", ^BOOL(NSString **r) {
    if (!HEAP) { *r = @"no heap"; return NO; }
    MTLTextureDescriptor *td = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA8Unorm width:64 height:64 mipmapped:NO];
    td.usage = MTLTextureUsageShaderRead; td.storageMode = MTLStorageModeShared;
    id<MTLTexture> t = [HEAP newTextureWithDescriptor:td];
    *r = t ? [NSString stringWithFormat:@"heap=%@ offset=%lu", t.heap ? @"yes" : @"no",
              (unsigned long)t.heapOffset] : @"nil";
    return t != nil; });
  check(@"heap.maxAvailableSizeWithAlignment", ^BOOL(NSString **r) {
    if (!HEAP) { *r = @"no heap"; return NO; }
    NSUInteger m = [HEAP maxAvailableSizeWithAlignment:256];
    *r = [NSString stringWithFormat:@"maxAvailable=%lu", (unsigned long)m];
    return m > 0; });
  check(@"heap.label_device", ^BOOL(NSString **r) {
    if (!HEAP) { *r = @"no heap"; return NO; }
    HEAP.label = @"probe-heap";
    *r = [NSString stringWithFormat:@"label=%@ device=%@", HEAP.label, HEAP.device.name];
    return [HEAP.label isEqualToString:@"probe-heap"] && HEAP.device == D; });
  check(@"heap.setPurgeableState", ^BOOL(NSString **r) {
    if (!HEAP) { *r = @"no heap"; return NO; }
    MTLPurgeableState p = [HEAP setPurgeableState:MTLPurgeableStateKeepCurrent];
    *r = [NSString stringWithFormat:@"prev=%lu", (unsigned long)p]; return YES; });
}

// ---------------------------------------------------------------- sampler
static void samplerChecks(void) {
  if (!section(@"sampler.")) return;
  struct { const char *n; MTLSamplerMinMagFilter minf, magf; MTLSamplerMipFilter mip;
           MTLSamplerAddressMode addr; MTLCompareFunction cmp; NSUInteger aniso; } combos[] = {
    {"nearest_clamp", MTLSamplerMinMagFilterNearest, MTLSamplerMinMagFilterNearest, MTLSamplerMipFilterNotMipmapped, MTLSamplerAddressModeClampToEdge, MTLCompareFunctionNever, 1},
    {"linear_mipLinear_repeat", MTLSamplerMinMagFilterLinear, MTLSamplerMinMagFilterLinear, MTLSamplerMipFilterLinear, MTLSamplerAddressModeRepeat, MTLCompareFunctionNever, 1},
    {"linear_mipNearest_mirror", MTLSamplerMinMagFilterLinear, MTLSamplerMinMagFilterLinear, MTLSamplerMipFilterNearest, MTLSamplerAddressModeMirrorRepeat, MTLCompareFunctionNever, 1},
    {"clampToZero", MTLSamplerMinMagFilterLinear, MTLSamplerMinMagFilterLinear, MTLSamplerMipFilterLinear, MTLSamplerAddressModeClampToZero, MTLCompareFunctionNever, 1},
    {"clampToBorderColor", MTLSamplerMinMagFilterLinear, MTLSamplerMinMagFilterLinear, MTLSamplerMipFilterLinear, MTLSamplerAddressModeClampToBorderColor, MTLCompareFunctionNever, 1},
    {"mirrorClampToEdge", MTLSamplerMinMagFilterLinear, MTLSamplerMinMagFilterLinear, MTLSamplerMipFilterLinear, MTLSamplerAddressModeMirrorClampToEdge, MTLCompareFunctionNever, 1},
    {"compare_lessEqual", MTLSamplerMinMagFilterLinear, MTLSamplerMinMagFilterLinear, MTLSamplerMipFilterLinear, MTLSamplerAddressModeClampToEdge, MTLCompareFunctionLessEqual, 1},
    {"anisotropy16", MTLSamplerMinMagFilterLinear, MTLSamplerMinMagFilterLinear, MTLSamplerMipFilterLinear, MTLSamplerAddressModeRepeat, MTLCompareFunctionNever, 16}};
  for (int i = 0; i < 8; i++) {
    typeof(combos[0]) cbm = combos[i];
    check([NSString stringWithFormat:@"sampler.create.%s", cbm.n], ^BOOL(NSString **r) {
      MTLSamplerDescriptor *sd = [MTLSamplerDescriptor new];
      sd.minFilter = cbm.minf; sd.magFilter = cbm.magf; sd.mipFilter = cbm.mip;
      sd.sAddressMode = cbm.addr; sd.tAddressMode = cbm.addr; sd.rAddressMode = cbm.addr;
      sd.compareFunction = cbm.cmp; sd.maxAnisotropy = cbm.aniso;
      if (cbm.addr == MTLSamplerAddressModeClampToBorderColor)
        sd.borderColor = MTLSamplerBorderColorOpaqueWhite;
      id<MTLSamplerState> s = [D newSamplerStateWithDescriptor:sd];
      *r = s ? @"created" : @"nil"; return s != nil; });
  }
  check(@"sampler.lodClamp_bias", ^BOOL(NSString **r) {
    MTLSamplerDescriptor *sd = [MTLSamplerDescriptor new];
    sd.minFilter = MTLSamplerMinMagFilterLinear; sd.magFilter = MTLSamplerMinMagFilterLinear;
    sd.mipFilter = MTLSamplerMipFilterLinear; sd.lodMinClamp = 0.5; sd.lodMaxClamp = 3.0;
    sd.lodBias = 0.25; sd.normalizedCoordinates = YES;
    id<MTLSamplerState> s = [D newSamplerStateWithDescriptor:sd];
    *r = s ? @"created" : @"nil"; return s != nil; });
  check(@"sampler.unnormalizedCoordinates", ^BOOL(NSString **r) {
    MTLSamplerDescriptor *sd = [MTLSamplerDescriptor new];
    sd.normalizedCoordinates = NO;
    sd.sAddressMode = MTLSamplerAddressModeClampToEdge; sd.tAddressMode = MTLSamplerAddressModeClampToEdge;
    id<MTLSamplerState> s = [D newSamplerStateWithDescriptor:sd];
    *r = s ? @"created" : @"nil"; return s != nil; });
  check(@"sampler.supportArgumentBuffers", ^BOOL(NSString **r) {
    MTLSamplerDescriptor *sd = [MTLSamplerDescriptor new];
    sd.supportArgumentBuffers = YES;
    id<MTLSamplerState> s = [D newSamplerStateWithDescriptor:sd];
    *r = s ? @"created" : @"nil"; return s != nil; });
  check(@"sampler.label_device", ^BOOL(NSString **r) {
    if (!SAMP) { *r = @"no sampler"; return NO; }
    *r = [NSString stringWithFormat:@"label=%@ device=%@ (label set via descriptor, readonly on state)",
          SAMP.label ?: @"-", SAMP.device.name];
    return SAMP.device == D; });
}

// ----------------------------------------------------------- event/shared
static void eventChecks(void) {
  if (!section(@"event.")) return;
  check(@"event.newEvent", ^BOOL(NSString **r) { *r = EV ? @"created" : @"nil"; return EV != nil; });
  check(@"event.label_device", ^BOOL(NSString **r) {
    if (!EV) { *r = @"no event"; return NO; }
    EV.label = @"probe-event";
    *r = [NSString stringWithFormat:@"label=%@ device=%@", EV.label, EV.device.name];
    return [EV.label isEqualToString:@"probe-event"]; });
  check(@"event.newSharedEvent", ^BOOL(NSString **r) { *r = SEV ? @"created" : @"nil"; return SEV != nil; });
  check(@"event.shared_signaledValue_set_get", ^BOOL(NSString **r) {
    if (!SEV) { *r = @"no shared event"; return NO; }
    SEV.signaledValue = 12345;
    *r = [NSString stringWithFormat:@"value=%llu", SEV.signaledValue];
    return SEV.signaledValue == 12345; });
  check(@"event.shared_label", ^BOOL(NSString **r) {
    if (!SEV) { *r = @"no shared event"; return NO; }
    SEV.label = @"probe-shared-event";
    *r = SEV.label ?: @""; return [SEV.label isEqualToString:@"probe-shared-event"]; });
  check(@"event.shared_notifyListener", ^BOOL(NSString **r) {
    if (!SEV) { *r = @"no shared event"; return NO; }
    MTLSharedEventListener *listener = [[MTLSharedEventListener alloc] initWithDispatchQueue:dispatch_get_global_queue(0, 0)];
    dispatch_semaphore_t sem = dispatch_semaphore_create(0);
    __block uint64_t got = 0;
    SEV.signaledValue = 100;
    [SEV notifyListener:listener atValue:101 block:^(id<MTLSharedEvent> e, uint64_t v) {
      got = v; dispatch_semaphore_signal(sem); }];
    SEV.signaledValue = 101;
    BOOL ok = dispatch_semaphore_wait(sem, dispatch_time(DISPATCH_TIME_NOW, 3 * NSEC_PER_SEC)) == 0;
    *r = [NSString stringWithFormat:@"notified=%d value=%llu", ok, got];
    return ok && got >= 101; });
  check(@"event.shared_newSharedEventHandle", ^BOOL(NSString **r) {
    if (!SEV) { *r = @"no shared event"; return NO; }
    id h = [SEV newSharedEventHandle];
    *r = h ? [NSString stringWithFormat:@"handle label=%@", [h label] ?: @"-"] : @"nil";
    return h != nil; });
  check(@"event.device_newSharedEventWithHandle", ^BOOL(NSString **r) {
    if (!SEV) { *r = @"no shared event"; return NO; }
    id h = [SEV newSharedEventHandle];
    if (!h) { *r = @"no handle"; return NO; }
    id<MTLSharedEvent> e2 = [D newSharedEventWithHandle:h];
    *r = e2 ? [NSString stringWithFormat:@"recreated value=%llu", e2.signaledValue] : @"nil";
    return e2 != nil; });
  check(@"event.newFence", ^BOOL(NSString **r) { *r = FENCE ? @"created" : @"nil"; return FENCE != nil; });
  check(@"event.fence_label_device", ^BOOL(NSString **r) {
    if (!FENCE) { *r = @"no fence"; return NO; }
    FENCE.label = @"probe-fence";
    *r = [NSString stringWithFormat:@"label=%@ device=%@", FENCE.label, FENCE.device.name];
    return [FENCE.label isEqualToString:@"probe-fence"]; });
}

// ---------------------------------------------- library/function/pipeline
static void libraryChecks(void) {
  if (!section(@"library.") && !section(@"pipeline.") && !section(@"function.")) return;
  check(@"library.newLibraryWithSource", ^BOOL(NSString **r) {
    NSError *e = nil;
    id<MTLLibrary> l = [D newLibraryWithSource:SHADER options:nil error:&e];
    *r = l ? [NSString stringWithFormat:@"functions=%@", [l.functionNames componentsJoinedByString:@","]]
           : (e.localizedDescription ?: @"nil");
    return l != nil; });
  check(@"library.newLibraryWithSource_compileOptions", ^BOOL(NSString **r) {
    MTLCompileOptions *o = [MTLCompileOptions new];
    o.languageVersion = MTLLanguageVersion3_0;
    o.fastMathEnabled = YES;
    NSError *e = nil;
    id<MTLLibrary> l = [D newLibraryWithSource:SHADER options:o error:&e];
    *r = l ? @"compiled lang3.0 fastMath" : (e.localizedDescription ?: @"nil");
    return l != nil; });
  check(@"library.newDefaultLibrary", ^BOOL(NSString **r) {
    id<MTLLibrary> l = [D newDefaultLibrary];
    *r = l ? [NSString stringWithFormat:@"functions=%lu", (unsigned long)l.functionNames.count]
           : @"nil (correct: no default.metallib in bare binary; packaging, not GPU)";
    return YES; });
  check(@"library.newLibraryWithData_invalid", ^BOOL(NSString **r) {
    // No .metallib handy in a bare binary; feeding garbage must fail cleanly,
    // not crash. ok = clean nil+error.
    NSData *junk = [@"not a metallib" dataUsingEncoding:NSUTF8StringEncoding];
    NSError *e = nil;
    id<MTLLibrary> l = [D newLibraryWithData:dispatch_data_create(junk.bytes, junk.length, nil, DISPATCH_DATA_DESTRUCTOR_DEFAULT) error:&e];
    *r = l ? @"unexpectedly accepted junk" : [NSString stringWithFormat:@"clean reject: %@", e.localizedDescription ?: @"nil+no error"];
    return l == nil; });
  check(@"library.functionNames_label_device", ^BOOL(NSString **r) {
    if (!LIB) { *r = @"no library"; return NO; }
    LIB.label = @"probe-lib";
    *r = [NSString stringWithFormat:@"label=%@ device=%@ names=%@", LIB.label, LIB.device.name,
          [LIB.functionNames componentsJoinedByString:@","]];
    return LIB.functionNames.count >= 7; });
  check(@"library.newFunctionWithName", ^BOOL(NSString **r) {
    if (!LIB) { *r = @"no library"; return NO; }
    id<MTLFunction> f = [LIB newFunctionWithName:@"vmain"];
    *r = f ? [NSString stringWithFormat:@"name=%@ type=%lu", f.name, (unsigned long)f.functionType] : @"nil";
    return f != nil; });
  check(@"library.newFunctionWithName_missing", ^BOOL(NSString **r) {
    if (!LIB) { *r = @"no library"; return NO; }
    id<MTLFunction> f = [LIB newFunctionWithName:@"no_such_function_xyz"];
    *r = f ? @"unexpectedly found" : @"clean nil for missing name";
    return f == nil; });
  check(@"library.newFunctionWithName_constantValues", ^BOOL(NSString **r) {
    if (!LIB) { *r = @"no library"; return NO; }
    MTLFunctionConstantValues *cv = [MTLFunctionConstantValues new];
    BOOL flag = YES;
    [cv setConstantValue:&flag type:MTLDataTypeBool atIndex:0];
    NSError *e = nil;
    id<MTLFunction> f = [LIB newFunctionWithName:@"kconst" constantValues:cv error:&e];
    *r = f ? @"specialized kconst flag=true" : (e.localizedDescription ?: @"nil");
    return f != nil; });
  check(@"function.properties_vertex", ^BOOL(NSString **r) {
    if (!LIB) { *r = @"no library"; return NO; }
    id<MTLFunction> f = [LIB newFunctionWithName:@"vmain"];
    *r = [NSString stringWithFormat:@"name=%@ type=%lu patch=%lu postTess=%lu attrs=%lu device=%@",
          f.name, (unsigned long)f.functionType, (unsigned long)f.patchType,
          (unsigned long)f.patchControlPointCount, (unsigned long)f.vertexAttributes.count, f.device.name];
    return f && f.functionType == MTLFunctionTypeVertex; });
  check(@"function.properties_kernel", ^BOOL(NSString **r) {
    if (!LIB) { *r = @"no library"; return NO; }
    id<MTLFunction> f = [LIB newFunctionWithName:@"kfill"];
    *r = [NSString stringWithFormat:@"name=%@ type=%lu", f.name, (unsigned long)f.functionType];
    return f && f.functionType == MTLFunctionTypeKernel; });
  check(@"function.newArgumentEncoder_bufferIndex", ^BOOL(NSString **r) {
    if (!LIB) { *r = @"no library"; return NO; }
    id<MTLFunction> f = [LIB newFunctionWithName:@"kfill"];
    id<MTLArgumentEncoder> ae = [f newArgumentEncoderWithBufferIndex:0];
    *r = ae ? [NSString stringWithFormat:@"encodedLength=%lu align=%lu", (unsigned long)ae.encodedLength,
               (unsigned long)ae.alignment] : @"nil";
    return ae != nil; });
  // render pipeline variants
  check(@"pipeline.render.basic", ^BOOL(NSString **r) {
    *r = RPS ? @"created" : @"nil"; return RPS != nil; });
  check(@"pipeline.render.properties", ^BOOL(NSString **r) {
    if (!RPS) { *r = @"no pipeline"; return NO; }
    *r = [NSString stringWithFormat:@"label=%@ device=%@ (label set via descriptor, readonly on state)",
          RPS.label ?: @"-", RPS.device.name];
    return RPS.device == D; });
  check(@"pipeline.render.blending", ^BOOL(NSString **r) {
    if (!LIB) { *r = @"no library"; return NO; }
    MTLRenderPipelineDescriptor *pd = [MTLRenderPipelineDescriptor new];
    pd.vertexFunction = [LIB newFunctionWithName:@"vmain"];
    pd.fragmentFunction = [LIB newFunctionWithName:@"fmain"];
    pd.colorAttachments[0].pixelFormat = MTLPixelFormatRGBA8Unorm;
    pd.colorAttachments[0].blendingEnabled = YES;
    pd.colorAttachments[0].rgbBlendOperation = MTLBlendOperationAdd;
    pd.colorAttachments[0].alphaBlendOperation = MTLBlendOperationMax;
    pd.colorAttachments[0].sourceRGBBlendFactor = MTLBlendFactorSourceAlpha;
    pd.colorAttachments[0].destinationRGBBlendFactor = MTLBlendFactorOneMinusSourceAlpha;
    pd.colorAttachments[0].sourceAlphaBlendFactor = MTLBlendFactorOne;
    pd.colorAttachments[0].destinationAlphaBlendFactor = MTLBlendFactorZero;
    pd.colorAttachments[0].writeMask = MTLColorWriteMaskAll;
    NSError *e = nil;
    id<MTLRenderPipelineState> ps = [D newRenderPipelineStateWithDescriptor:pd error:&e];
    *r = ps ? @"created" : (e.localizedDescription ?: @"nil"); return ps != nil; });
  check(@"pipeline.render.depthStencilFormats", ^BOOL(NSString **r) {
    if (!LIB) { *r = @"no library"; return NO; }
    MTLRenderPipelineDescriptor *pd = [MTLRenderPipelineDescriptor new];
    pd.vertexFunction = [LIB newFunctionWithName:@"vmain"];
    pd.fragmentFunction = [LIB newFunctionWithName:@"fmain"];
    pd.colorAttachments[0].pixelFormat = MTLPixelFormatBGRA8Unorm;
    pd.depthAttachmentPixelFormat = MTLPixelFormatDepth32Float_Stencil8;
    pd.stencilAttachmentPixelFormat = MTLPixelFormatDepth32Float_Stencil8;
    NSError *e = nil;
    id<MTLRenderPipelineState> ps = [D newRenderPipelineStateWithDescriptor:pd error:&e];
    *r = ps ? @"created" : (e.localizedDescription ?: @"nil"); return ps != nil; });
  check(@"pipeline.render.mrt_4attachments", ^BOOL(NSString **r) {
    if (!LIB) { *r = @"no library"; return NO; }
    MTLRenderPipelineDescriptor *pd = [MTLRenderPipelineDescriptor new];
    pd.vertexFunction = [LIB newFunctionWithName:@"vmain"];
    pd.fragmentFunction = [LIB newFunctionWithName:@"fmain"];
    for (int i = 0; i < 4; i++) pd.colorAttachments[i].pixelFormat = MTLPixelFormatRGBA8Unorm;
    NSError *e = nil;
    id<MTLRenderPipelineState> ps = [D newRenderPipelineStateWithDescriptor:pd error:&e];
    *r = ps ? @"created MRT4" : (e.localizedDescription ?: @"nil"); return ps != nil; });
  check(@"pipeline.render.msaa4", ^BOOL(NSString **r) {
    if (!LIB) { *r = @"no library"; return NO; }
    MTLRenderPipelineDescriptor *pd = [MTLRenderPipelineDescriptor new];
    pd.vertexFunction = [LIB newFunctionWithName:@"vmain"];
    pd.fragmentFunction = [LIB newFunctionWithName:@"fmain"];
    pd.colorAttachments[0].pixelFormat = MTLPixelFormatRGBA8Unorm;
    pd.rasterSampleCount = 4;
    NSError *e = nil;
    id<MTLRenderPipelineState> ps = [D newRenderPipelineStateWithDescriptor:pd error:&e];
    *r = ps ? @"created rasterSampleCount=4" : (e.localizedDescription ?: @"nil"); return ps != nil; });
  check(@"pipeline.render.vertexDescriptor", ^BOOL(NSString **r) {
    if (!LIB) { *r = @"no library"; return NO; }
    MTLVertexDescriptor *vd = [MTLVertexDescriptor new];
    vd.attributes[0].format = MTLVertexFormatFloat2; vd.attributes[0].offset = 0; vd.attributes[0].bufferIndex = 0;
    vd.layouts[0].stride = 8; vd.layouts[0].stepFunction = MTLVertexStepFunctionPerVertex;
    MTLRenderPipelineDescriptor *pd = [MTLRenderPipelineDescriptor new];
    pd.vertexFunction = [LIB newFunctionWithName:@"vbuf"];
    pd.fragmentFunction = [LIB newFunctionWithName:@"fmain"];
    pd.vertexDescriptor = vd;
    pd.colorAttachments[0].pixelFormat = MTLPixelFormatRGBA8Unorm;
    NSError *e = nil;
    id<MTLRenderPipelineState> ps = [D newRenderPipelineStateWithDescriptor:pd error:&e];
    *r = ps ? @"created" : (e.localizedDescription ?: @"nil"); return ps != nil; });
  check(@"pipeline.render.alphaToCoverage_one", ^BOOL(NSString **r) {
    if (!LIB) { *r = @"no library"; return NO; }
    MTLRenderPipelineDescriptor *pd = [MTLRenderPipelineDescriptor new];
    pd.vertexFunction = [LIB newFunctionWithName:@"vmain"];
    pd.fragmentFunction = [LIB newFunctionWithName:@"fmain"];
    pd.colorAttachments[0].pixelFormat = MTLPixelFormatRGBA8Unorm;
    pd.alphaToCoverageEnabled = YES; pd.alphaToOneEnabled = YES; pd.rasterSampleCount = 4;
    NSError *e = nil;
    id<MTLRenderPipelineState> ps = [D newRenderPipelineStateWithDescriptor:pd error:&e];
    *r = ps ? @"created" : (e.localizedDescription ?: @"nil"); return ps != nil; });
  check(@"pipeline.render.inputPrimitiveTopology", ^BOOL(NSString **r) {
    if (!LIB) { *r = @"no library"; return NO; }
    MTLRenderPipelineDescriptor *pd = [MTLRenderPipelineDescriptor new];
    pd.vertexFunction = [LIB newFunctionWithName:@"vmain"];
    pd.fragmentFunction = [LIB newFunctionWithName:@"fmain"];
    pd.colorAttachments[0].pixelFormat = MTLPixelFormatRGBA8Unorm;
    pd.inputPrimitiveTopology = MTLPrimitiveTopologyClassTriangle;
    NSError *e = nil;
    id<MTLRenderPipelineState> ps = [D newRenderPipelineStateWithDescriptor:pd error:&e];
    *r = ps ? @"created" : (e.localizedDescription ?: @"nil"); return ps != nil; });
  check(@"pipeline.render.tessellationFactors", ^BOOL(NSString **r) {
    if (!LIB) { *r = @"no library"; return NO; }
    MTLRenderPipelineDescriptor *pd = [MTLRenderPipelineDescriptor new];
    pd.vertexFunction = [LIB newFunctionWithName:@"vmain"];
    pd.fragmentFunction = [LIB newFunctionWithName:@"fmain"];
    pd.colorAttachments[0].pixelFormat = MTLPixelFormatRGBA8Unorm;
    pd.maxTessellationFactor = 16;
    pd.tessellationFactorScaleEnabled = YES;
    pd.tessellationFactorFormat = MTLTessellationFactorFormatHalf;
    pd.tessellationControlPointIndexType = MTLTessellationControlPointIndexTypeUInt16;
    pd.tessellationFactorStepFunction = MTLTessellationFactorStepFunctionPerPatch;
    pd.tessellationOutputWindingOrder = MTLWindingClockwise;
    pd.tessellationPartitionMode = MTLTessellationPartitionModeFractionalOdd;
    NSError *e = nil;
    id<MTLRenderPipelineState> ps = [D newRenderPipelineStateWithDescriptor:pd error:&e];
    *r = ps ? @"created (tessellation descriptor accepted)" : (e.localizedDescription ?: @"nil");
    return ps != nil; });
  check(@"pipeline.render.withReflection", ^BOOL(NSString **r) {
    if (!LIB) { *r = @"no library"; return NO; }
    MTLRenderPipelineDescriptor *pd = [MTLRenderPipelineDescriptor new];
    pd.vertexFunction = [LIB newFunctionWithName:@"vmain"];
    pd.fragmentFunction = [LIB newFunctionWithName:@"ftex"];
    pd.colorAttachments[0].pixelFormat = MTLPixelFormatRGBA8Unorm;
    MTLRenderPipelineReflection *refl = nil; NSError *e = nil;
    id<MTLRenderPipelineState> ps = [D newRenderPipelineStateWithDescriptor:pd
      options:MTLPipelineOptionArgumentInfo | MTLPipelineOptionBufferTypeInfo
      reflection:&refl error:&e];
    *r = ps ? [NSString stringWithFormat:@"vertexArgs=%lu fragmentArgs=%lu",
               (unsigned long)refl.vertexArguments.count, (unsigned long)refl.fragmentArguments.count]
            : (e.localizedDescription ?: @"nil");
    return ps != nil && refl != nil; });
  check(@"pipeline.render.async", ^BOOL(NSString **r) {
    if (!LIB) { *r = @"no library"; return NO; }
    MTLRenderPipelineDescriptor *pd = [MTLRenderPipelineDescriptor new];
    pd.vertexFunction = [LIB newFunctionWithName:@"vmain"];
    pd.fragmentFunction = [LIB newFunctionWithName:@"fmain"];
    pd.colorAttachments[0].pixelFormat = MTLPixelFormatRGBA8Unorm;
    dispatch_semaphore_t sem = dispatch_semaphore_create(0);
    __block BOOL ok = NO; __block NSString *err = nil;
    [D newRenderPipelineStateWithDescriptor:pd completionHandler:^(id<MTLRenderPipelineState> ps, NSError *e) {
      ok = ps != nil; err = e.localizedDescription; dispatch_semaphore_signal(sem); }];
    BOOL waited = dispatch_semaphore_wait(sem, dispatch_time(DISPATCH_TIME_NOW, 6 * NSEC_PER_SEC)) == 0;
    *r = waited ? (ok ? @"async created" : (err ?: @"async nil")) : @"async timeout";
    return waited && ok; });
  // compute pipeline
  check(@"pipeline.compute.basic_properties", ^BOOL(NSString **r) {
    if (!CPS) { *r = @"nil"; return NO; }
    *r = [NSString stringWithFormat:@"label=%@ threadExecWidth=%lu maxThreadsPerTG=%lu staticTGMem=%lu",
          CPS.label ?: @"-", (unsigned long)CPS.threadExecutionWidth,
          (unsigned long)CPS.maxTotalThreadsPerThreadgroup, (unsigned long)CPS.staticThreadgroupMemoryLength];
    return CPS.threadExecutionWidth > 0; });
  check(@"pipeline.compute.descriptor", ^BOOL(NSString **r) {
    if (!LIB) { *r = @"no library"; return NO; }
    MTLComputePipelineDescriptor *cd = [MTLComputePipelineDescriptor new];
    cd.computeFunction = [LIB newFunctionWithName:@"kfill"];
    cd.threadGroupSizeIsMultipleOfThreadExecutionWidth = YES;
    cd.maxTotalThreadsPerThreadgroup = 256;
    NSError *e = nil;
    id<MTLComputePipelineState> ps = [D newComputePipelineStateWithDescriptor:cd options:0 reflection:nil error:&e];
    *r = ps ? @"created" : (e.localizedDescription ?: @"nil"); return ps != nil; });
  check(@"pipeline.compute.withReflection", ^BOOL(NSString **r) {
    if (!LIB) { *r = @"no library"; return NO; }
    MTLComputePipelineReflection *refl = nil; NSError *e = nil;
    id<MTLComputePipelineState> ps = [D newComputePipelineStateWithFunction:[LIB newFunctionWithName:@"kfill"]
      options:MTLPipelineOptionArgumentInfo reflection:&refl error:&e];
    *r = ps ? [NSString stringWithFormat:@"args=%lu", (unsigned long)refl.arguments.count]
            : (e.localizedDescription ?: @"nil");
    return ps != nil && refl != nil; });
  check(@"pipeline.compute.async", ^BOOL(NSString **r) {
    if (!LIB) { *r = @"no library"; return NO; }
    dispatch_semaphore_t sem = dispatch_semaphore_create(0);
    __block BOOL ok = NO; __block NSString *err = nil;
    [D newComputePipelineStateWithFunction:[LIB newFunctionWithName:@"kfill"]
      completionHandler:^(id<MTLComputePipelineState> ps, NSError *e) {
        ok = ps != nil; err = e.localizedDescription; dispatch_semaphore_signal(sem); }];
    BOOL waited = dispatch_semaphore_wait(sem, dispatch_time(DISPATCH_TIME_NOW, 6 * NSEC_PER_SEC)) == 0;
    *r = waited ? (ok ? @"async created" : (err ?: @"async nil")) : @"async timeout";
    return waited && ok; });
  // depth-stencil state combos
  int cmps[] = {MTLCompareFunctionNever, MTLCompareFunctionLess, MTLCompareFunctionEqual,
                MTLCompareFunctionLessEqual, MTLCompareFunctionGreater, MTLCompareFunctionNotEqual,
                MTLCompareFunctionGreaterEqual, MTLCompareFunctionAlways};
  const char *cmpNames[] = {"Never","Less","Equal","LessEqual","Greater","NotEqual","GreaterEqual","Always"};
  for (int i = 0; i < 8; i++) {
    MTLCompareFunction c = cmps[i];
    check([NSString stringWithFormat:@"pipeline.depthStencil.compare.%s", cmpNames[i]], ^BOOL(NSString **r) {
      MTLDepthStencilDescriptor *d = [MTLDepthStencilDescriptor new];
      d.depthCompareFunction = c; d.depthWriteEnabled = YES;
      id<MTLDepthStencilState> s = [D newDepthStencilStateWithDescriptor:d];
      *r = s ? @"created" : @"nil"; return s != nil; });
  }
  check(@"pipeline.depthStencil.stencilOps", ^BOOL(NSString **r) {
    MTLDepthStencilDescriptor *d = [MTLDepthStencilDescriptor new];
    d.depthCompareFunction = MTLCompareFunctionLessEqual; d.depthWriteEnabled = YES;
    MTLStencilDescriptor *sd = [MTLStencilDescriptor new];
    sd.stencilCompareFunction = MTLCompareFunctionAlways;
    sd.stencilFailureOperation = MTLStencilOperationKeep;
    sd.depthFailureOperation = MTLStencilOperationIncrementClamp;
    sd.depthStencilPassOperation = MTLStencilOperationReplace;
    sd.readMask = 0xff; sd.writeMask = 0xff;
    d.frontFaceStencil = sd; d.backFaceStencil = sd;
    id<MTLDepthStencilState> s = [D newDepthStencilStateWithDescriptor:d];
    *r = s ? [NSString stringWithFormat:@"created label=%@", s.label ?: @"-"] : @"nil";
    return s != nil; });
  // indirect command buffer / argument encoder / tables / archives / residency
  check(@"pipeline.indirectCommandBuffer_create", ^BOOL(NSString **r) {
    *r = ICB ? [NSString stringWithFormat:@"size=%lu", (unsigned long)ICB.size] : @"nil";
    return ICB != nil; });
  check(@"pipeline.argumentEncoder_fromFunction", ^BOOL(NSString **r) {
    if (!LIB) { *r = @"no library"; return NO; }
    id<MTLFunction> f = [LIB newFunctionWithName:@"ftex"];
    id<MTLArgumentEncoder> ae = [f newArgumentEncoderWithBufferIndex:0];
    if (!ae) { *r = @"nil encoder"; return NO; }
    id<MTLBuffer> ab = [D newBufferWithLength:ae.encodedLength options:MTLResourceStorageModeShared];
    [ae setArgumentBuffer:ab offset:0];
    [ae setTexture:TEX atIndex:0];
    [ae setSamplerState:SAMP atIndex:0];
    *r = [NSString stringWithFormat:@"encodedLength=%lu set texture+sampler ok", (unsigned long)ae.encodedLength];
    return YES; });
  check(@"pipeline.visibleFunctionTable", ^BOOL(NSString **r) {
    MTLVisibleFunctionTableDescriptor *d = [MTLVisibleFunctionTableDescriptor new];
    d.functionCount = 4;
    id t = CPS && [CPS respondsToSelector:@selector(newVisibleFunctionTableWithDescriptor:)] ? [(id)CPS newVisibleFunctionTableWithDescriptor:d] : nil;
    *r = t ? @"created" : @"nil"; return t != nil; });
  check(@"pipeline.intersectionFunctionTable", ^BOOL(NSString **r) {
    MTLIntersectionFunctionTableDescriptor *d = [MTLIntersectionFunctionTableDescriptor new];
    d.functionCount = 4;
    id t = CPS && [CPS respondsToSelector:@selector(newIntersectionFunctionTableWithDescriptor:)] ? [(id)CPS newIntersectionFunctionTableWithDescriptor:d] : nil;
    *r = t ? @"created" : @"nil"; return t != nil; });
  check(@"pipeline.binaryArchive", ^BOOL(NSString **r) {
    MTLBinaryArchiveDescriptor *d = [MTLBinaryArchiveDescriptor new];
    NSError *e = nil;
    id a = [D newBinaryArchiveWithDescriptor:d error:&e];
    *r = a ? @"created" : (e.localizedDescription ?: @"nil"); return a != nil; });
  check(@"pipeline.counterSampleBuffer", ^BOOL(NSString **r) {
    NSArray *sets = D.counterSets;
    if (!sets.count) { *r = @"no counter sets"; return NO; }
    MTLCounterSampleBufferDescriptor *d = [MTLCounterSampleBufferDescriptor new];
    d.counterSet = sets[0]; d.storageMode = MTLStorageModeShared; d.sampleCount = 16;
    NSError *e = nil;
    id b = [D newCounterSampleBufferWithDescriptor:d error:&e];
    *r = b ? @"created" : (e.localizedDescription ?: @"nil"); return b != nil; });
  check(@"pipeline.residencySet", ^BOOL(NSString **r) {
    if (![D respondsToSelector:@selector(newResidencySetWithDescriptor:error:)]) {
      *r = @"selector absent"; return NO; }
    Class cls = NSClassFromString(@"MTLResidencySetDescriptor");
    if (!cls) { *r = @"MTLResidencySetDescriptor class absent"; return NO; }
    id d = [cls new];
    NSError *e = nil;
    id s = [(id)D newResidencySetWithDescriptor:d error:&e];
    *r = s ? @"created" : (e.localizedDescription ?: @"nil"); return s != nil; });
  check(@"pipeline.dynamicLibrary_fromLibrary", ^BOOL(NSString **r) {
    if (!LIB) { *r = @"no library"; return NO; }
    NSError *e = nil;
    id dl = [D newDynamicLibrary:LIB error:&e];
    *r = dl ? @"created" : (e.localizedDescription ?: @"nil"); return dl != nil; });
  check(@"pipeline.accelerationStructure_create", ^BOOL(NSString **r) {
    MTLAccelerationStructureDescriptor *ad = [MTLPrimitiveAccelerationStructureDescriptor descriptor];
    MTLAccelerationStructureSizes s = [D accelerationStructureSizesWithDescriptor:ad];
    if (s.accelerationStructureSize == 0) { *r = @"size 0 (raytracing absent)"; return NO; }
    id as = [D newAccelerationStructureWithSize:s.accelerationStructureSize];
    *r = as ? @"created" : @"nil"; return as != nil; });
  check(@"pipeline.mtl4_commandQueue", ^BOOL(NSString **r) {
    SEL sel = NSSelectorFromString(@"newMTL4CommandQueue");
    if (![D respondsToSelector:sel]) { *r = @"newMTL4CommandQueue selector absent"; return NO; }
    id q = [D performSelector:sel];
    *r = q ? @"created MTL4 queue" : @"nil"; return q != nil; });
}

// ------------------------------------------------- protocol responds scan
// Every method the SDK protocol declares (required + optional, instance),
// checked against the live Arcturus object. This is the method-coverage
// denominator; exercise.* below then actually calls the safe subset.
static void respondsFor(NSString *cat, id obj, Protocol *proto) {
  if (!obj || !proto) {
    check([NSString stringWithFormat:@"responds.%@.object", cat], ^BOOL(NSString **r) {
      *r = obj ? @"protocol absent at runtime" : @"object nil, cannot scan"; return NO; });
    return;
  }
  NSMutableSet *seen = [NSMutableSet set];
  for (int req = 1; req >= 0; req--) {
    unsigned int n = 0;
    struct objc_method_description *list =
      protocol_copyMethodDescriptionList(proto, req, YES, &n);
    for (unsigned int i = 0; i < n; i++) {
      NSString *sel = NSStringFromSelector(list[i].name);
      if ([seen containsObject:sel]) continue;
      [seen addObject:sel];
      NSString *name = [NSString stringWithFormat:@"responds.%@.%@", cat,
                        [sel stringByReplacingOccurrencesOfString:@":" withString:@"_"]];
      if (FILTER && ![name hasPrefix:FILTER]) continue;
      SEL s = list[i].name;
      check(name, ^BOOL(NSString **r) {
        BOOL v = [obj respondsToSelector:s];
        *r = v ? @"responds" : @"does not respond";
        return v; });
    }
    free(list);
  }
}
static void respondsChecks(void) {
  if (!section(@"responds.")) return;
  respondsFor(@"device", D, @protocol(MTLDevice));
  respondsFor(@"queue", Q, @protocol(MTLCommandQueue));
  respondsFor(@"buffer", BUF, @protocol(MTLBuffer));
  respondsFor(@"texture", TEX, @protocol(MTLTexture));
  respondsFor(@"heap", HEAP, @protocol(MTLHeap));
  respondsFor(@"sampler", SAMP, @protocol(MTLSamplerState));
  respondsFor(@"event", EV, @protocol(MTLEvent));
  respondsFor(@"sharedEvent", SEV, @protocol(MTLSharedEvent));
  respondsFor(@"library", LIB, @protocol(MTLLibrary));
  respondsFor(@"function", LIB ? [LIB newFunctionWithName:@"vmain"] : nil, @protocol(MTLFunction));
  respondsFor(@"renderPipeline", RPS, @protocol(MTLRenderPipelineState));
  respondsFor(@"computePipeline", CPS, @protocol(MTLComputePipelineState));
  respondsFor(@"depthStencil", DSS, @protocol(MTLDepthStencilState));
  respondsFor(@"fence", FENCE, @protocol(MTLFence));
  respondsFor(@"indirectCommandBuffer", ICB, @protocol(MTLIndirectCommandBuffer));
  respondsFor(@"resource", BUF, @protocol(MTLResource));
  respondsFor(@"allocation", BUF, @protocol(MTLAllocation));
  // encoders: create one of each, scan, end encoding
  {
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    respondsFor(@"commandBuffer", cb, @protocol(MTLCommandBuffer));
    id<MTLRenderCommandEncoder> re = [cb renderCommandEncoderWithDescriptor:passFor(makeRT(64, 64))];
    respondsFor(@"renderEncoder", re, @protocol(MTLRenderCommandEncoder));
    respondsFor(@"commandEncoder", re, @protocol(MTLCommandEncoder));
    [re endEncoding]; waitCB(cb);
  }
  {
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    id<MTLComputeCommandEncoder> ce = [cb computeCommandEncoder];
    respondsFor(@"computeEncoder", ce, @protocol(MTLComputeCommandEncoder));
    [ce endEncoding]; waitCB(cb);
  }
  {
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    id<MTLBlitCommandEncoder> be = [cb blitCommandEncoder];
    respondsFor(@"blitEncoder", be, @protocol(MTLBlitCommandEncoder));
    [be endEncoding]; waitCB(cb);
  }
  {
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    id<MTLParallelRenderCommandEncoder> pe =
      [cb parallelRenderCommandEncoderWithDescriptor:passFor(makeRT(64, 64))];
    respondsFor(@"parallelRenderEncoder", pe, @protocol(MTLParallelRenderCommandEncoder));
    if (pe) [pe endEncoding];
    waitCB(cb);
  }
}

// ------------------------------------------------------- exercise: render
static BOOL renderOnce(NSString **r, void (^bind)(id<MTLRenderCommandEncoder> re)) {
  id<MTLTexture> t = makeRT(64, 64);
  id<MTLCommandBuffer> cb = [Q commandBuffer];
  id<MTLRenderCommandEncoder> re = [cb renderCommandEncoderWithDescriptor:passFor(t)];
  if (RPS) [re setRenderPipelineState:RPS];
  if (bind) bind(re);
  [re drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
  [re endEncoding];
  BOOL ok = waitCB(cb);
  *r = [NSString stringWithFormat:@"ok=%d err=%@", ok, cb.error.localizedDescription ?: @"-"];
  return ok && !cb.error;
}
static void exerciseRender(void) {
  if (!section(@"exercise.render.")) return;
  check(@"exercise.render.setViewport_scissor", ^BOOL(NSString **r) {
    return renderOnce(r, ^(id<MTLRenderCommandEncoder> re) {
      [re setViewport:(MTLViewport){0, 0, 64, 64, 0, 1}];
      [re setScissorRect:(MTLScissorRect){0, 0, 64, 64}]; }); });
  check(@"exercise.render.setViewports_scissorRects", ^BOOL(NSString **r) {
    return renderOnce(r, ^(id<MTLRenderCommandEncoder> re) {
      MTLViewport vps[1] = {{0, 0, 64, 64, 0, 1}};
      MTLScissorRect srs[1] = {{0, 0, 64, 64}};
      [re setViewports:vps count:1]; [re setScissorRects:srs count:1]; }); });
  check(@"exercise.render.cull_winding_fillMode", ^BOOL(NSString **r) {
    return renderOnce(r, ^(id<MTLRenderCommandEncoder> re) {
      [re setCullMode:MTLCullModeBack];
      [re setFrontFacingWinding:MTLWindingCounterClockwise];
      [re setTriangleFillMode:MTLTriangleFillModeFill]; }); });
  check(@"exercise.render.depthBias_depthClipMode", ^BOOL(NSString **r) {
    return renderOnce(r, ^(id<MTLRenderCommandEncoder> re) {
      [re setDepthBias:0.001 slopeScale:1.0 clamp:0.01];
      [re setDepthClipMode:MTLDepthClipModeClamp]; }); });
  check(@"exercise.render.depthStencilState_stencilRef", ^BOOL(NSString **r) {
    return renderOnce(r, ^(id<MTLRenderCommandEncoder> re) {
      if (DSS) [re setDepthStencilState:DSS];
      [re setStencilReferenceValue:1];
      [re setStencilFrontReferenceValue:1 backReferenceValue:2]; }); });
  check(@"exercise.render.blendColor", ^BOOL(NSString **r) {
    return renderOnce(r, ^(id<MTLRenderCommandEncoder> re) {
      [re setBlendColorRed:0.25 green:0.5 blue:0.75 alpha:1.0]; }); });
  check(@"exercise.render.vertexBuffer_bytes", ^BOOL(NSString **r) {
    return renderOnce(r, ^(id<MTLRenderCommandEncoder> re) {
      float v[4] = {0, 0, 0, 0};
      [re setVertexBuffer:BUF offset:0 atIndex:0];
      [re setVertexBytes:v length:sizeof(v) atIndex:1];
      [re setVertexBufferOffset:16 atIndex:0]; }); });
  check(@"exercise.render.fragmentBuffer_bytes_texture_sampler", ^BOOL(NSString **r) {
    return renderOnce(r, ^(id<MTLRenderCommandEncoder> re) {
      float c[4] = {1, 0, 0, 1};
      [re setFragmentBuffer:BUF offset:0 atIndex:0];
      [re setFragmentBytes:c length:sizeof(c) atIndex:1];
      [re setFragmentBufferOffset:16 atIndex:0];
      [re setFragmentTexture:TEX atIndex:0];
      [re setFragmentSamplerState:SAMP atIndex:0];
      [re setFragmentSamplerState:SAMP lodMinClamp:0 lodMaxClamp:4 atIndex:1]; }); });
  check(@"exercise.render.vertexTexture_sampler", ^BOOL(NSString **r) {
    return renderOnce(r, ^(id<MTLRenderCommandEncoder> re) {
      [re setVertexTexture:TEX atIndex:0];
      [re setVertexSamplerState:SAMP atIndex:0];
      [re setVertexSamplerState:SAMP lodMinClamp:0 lodMaxClamp:4 atIndex:1]; }); });
  check(@"exercise.render.setBuffers_textures_samplers_arrays", ^BOOL(NSString **r) {
    return renderOnce(r, ^(id<MTLRenderCommandEncoder> re) {
      id<MTLBuffer> bufs[2] = {BUF, BUF2}; NSUInteger offs[2] = {0, 0};
      [re setVertexBuffers:bufs offsets:offs withRange:NSMakeRange(0, 2)];
      [re setFragmentBuffers:bufs offsets:offs withRange:NSMakeRange(0, 2)];
      id<MTLTexture> texs[1] = {TEX};
      [re setVertexTextures:texs withRange:NSMakeRange(0, 1)];
      [re setFragmentTextures:texs withRange:NSMakeRange(0, 1)];
      id<MTLSamplerState> samps[1] = {SAMP};
      [re setVertexSamplerStates:samps withRange:NSMakeRange(0, 1)];
      [re setFragmentSamplerStates:samps withRange:NSMakeRange(0, 1)];
      float lod[1] = {0};
      [re setFragmentSamplerStates:samps lodMinClamps:lod lodMaxClamps:lod withRange:NSMakeRange(0, 1)]; }); });
  check(@"exercise.render.useResource_useHeap", ^BOOL(NSString **r) {
    return renderOnce(r, ^(id<MTLRenderCommandEncoder> re) {
      [re useResource:BUF usage:MTLResourceUsageRead stages:MTLRenderStageVertex];
      id<MTLResource> res[1] = {TEX};
      [re useResources:res count:1 usage:MTLResourceUsageRead stages:MTLRenderStageFragment];
      if (HEAP) [re useHeap:HEAP stages:MTLRenderStageFragment]; }); });
  check(@"exercise.render.memoryBarrier_fence", ^BOOL(NSString **r) {
    return renderOnce(r, ^(id<MTLRenderCommandEncoder> re) {
      [re memoryBarrierWithScope:MTLBarrierScopeBuffers
                    afterStages:MTLRenderStageVertex beforeStages:MTLRenderStageFragment];
      id<MTLResource> res[1] = {BUF};
      [re memoryBarrierWithResources:res count:1
                        afterStages:MTLRenderStageVertex beforeStages:MTLRenderStageFragment];
      if (FENCE) { [re updateFence:FENCE afterStages:MTLRenderStageFragment];
                   [re waitForFence:FENCE beforeStages:MTLRenderStageVertex]; } }); });
  check(@"exercise.render.visibilityResultMode", ^BOOL(NSString **r) {
    id<MTLTexture> t = makeRT(64, 64);
    MTLRenderPassDescriptor *rp = passFor(t);
    rp.visibilityResultBuffer = [D newBufferWithLength:4096 options:MTLResourceStorageModeShared];
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    id<MTLRenderCommandEncoder> re = [cb renderCommandEncoderWithDescriptor:rp];
    if (RPS) [re setRenderPipelineState:RPS];
    [re setVisibilityResultMode:MTLVisibilityResultModeBoolean offset:0];
    [re drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
    [re setVisibilityResultMode:MTLVisibilityResultModeDisabled offset:0];
    [re endEncoding];
    BOOL ok = waitCB(cb);
    *r = [NSString stringWithFormat:@"ok=%d err=%@", ok, cb.error.localizedDescription ?: @"-"];
    return ok && !cb.error; });
  check(@"exercise.render.drawInstanced_baseVertex_baseInstance", ^BOOL(NSString **r) {
    id<MTLTexture> t = makeRT(64, 64);
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    id<MTLRenderCommandEncoder> re = [cb renderCommandEncoderWithDescriptor:passFor(t)];
    if (RPS) [re setRenderPipelineState:RPS];
    [re drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3 instanceCount:2];
    [re drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3 instanceCount:2 baseInstance:1];
    [re endEncoding];
    BOOL ok = waitCB(cb);
    *r = [NSString stringWithFormat:@"ok=%d err=%@", ok, cb.error.localizedDescription ?: @"-"];
    return ok && !cb.error; });
  check(@"exercise.render.drawIndexed_instanced", ^BOOL(NSString **r) {
    uint16_t idx[3] = {0, 1, 2};
    id<MTLBuffer> ib = [D newBufferWithBytes:idx length:sizeof(idx) options:MTLResourceStorageModeShared];
    id<MTLTexture> t = makeRT(64, 64);
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    id<MTLRenderCommandEncoder> re = [cb renderCommandEncoderWithDescriptor:passFor(t)];
    if (RPS) [re setRenderPipelineState:RPS];
    [re drawIndexedPrimitives:MTLPrimitiveTypeTriangle indexCount:3 indexType:MTLIndexTypeUInt16
                  indexBuffer:ib indexBufferOffset:0];
    [re drawIndexedPrimitives:MTLPrimitiveTypeTriangle indexCount:3 indexType:MTLIndexTypeUInt16
                  indexBuffer:ib indexBufferOffset:0 instanceCount:2];
    [re drawIndexedPrimitives:MTLPrimitiveTypeTriangle indexCount:3 indexType:MTLIndexTypeUInt16
                  indexBuffer:ib indexBufferOffset:0 instanceCount:2 baseVertex:0 baseInstance:0];
    [re endEncoding];
    BOOL ok = waitCB(cb);
    *r = [NSString stringWithFormat:@"ok=%d err=%@", ok, cb.error.localizedDescription ?: @"-"];
    return ok && !cb.error; });
  check(@"exercise.render.drawIndirect", ^BOOL(NSString **r) {
    MTLDrawPrimitivesIndirectArguments args = {3, 1, 0, 0};
    id<MTLBuffer> ab = [D newBufferWithBytes:&args length:sizeof(args) options:MTLResourceStorageModeShared];
    uint16_t idx[3] = {0, 1, 2};
    id<MTLBuffer> ib = [D newBufferWithBytes:idx length:sizeof(idx) options:MTLResourceStorageModeShared];
    MTLDrawIndexedPrimitivesIndirectArguments iargs = {3, 1, 0, 0, 0};
    id<MTLBuffer> iab = [D newBufferWithBytes:&iargs length:sizeof(iargs) options:MTLResourceStorageModeShared];
    id<MTLTexture> t = makeRT(64, 64);
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    id<MTLRenderCommandEncoder> re = [cb renderCommandEncoderWithDescriptor:passFor(t)];
    if (RPS) [re setRenderPipelineState:RPS];
    [re drawPrimitives:MTLPrimitiveTypeTriangle indirectBuffer:ab indirectBufferOffset:0];
    [re drawIndexedPrimitives:MTLPrimitiveTypeTriangle indexType:MTLIndexTypeUInt16
                  indexBuffer:ib indexBufferOffset:0 indirectBuffer:iab indirectBufferOffset:0];
    [re endEncoding];
    BOOL ok = waitCB(cb);
    *r = [NSString stringWithFormat:@"ok=%d err=%@", ok, cb.error.localizedDescription ?: @"-"];
    return ok && !cb.error; });
  check(@"exercise.render.executeCommandsInBuffer_ICB", ^BOOL(NSString **r) {
    if (!ICB) { *r = @"no ICB"; return NO; }
    id<MTLIndirectRenderCommand> cmd = [ICB indirectRenderCommandAtIndex:0];
    if (!cmd) { *r = @"nil indirect command"; return NO; }
    if (RPS) [cmd setRenderPipelineState:RPS];
    [cmd drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3 instanceCount:1 baseInstance:0];
    id<MTLTexture> t = makeRT(64, 64);
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    id<MTLRenderCommandEncoder> re = [cb renderCommandEncoderWithDescriptor:passFor(t)];
    [re executeCommandsInBuffer:ICB withRange:NSMakeRange(0, 1)];
    [re endEncoding];
    BOOL ok = waitCB(cb);
    *r = [NSString stringWithFormat:@"ok=%d err=%@", ok, cb.error.localizedDescription ?: @"-"];
    return ok && !cb.error; });
  check(@"exercise.render.tileBuffer_stageIn", ^BOOL(NSString **r) {
    return renderOnce(r, ^(id<MTLRenderCommandEncoder> re) {
      if ([re respondsToSelector:@selector(setTileBuffer:offset:atIndex:)])
        [re setTileBuffer:BUF offset:0 atIndex:0];
      if ([re respondsToSelector:@selector(setStageInRegion:)])
        [(id)re setStageInRegion:MTLRegionMake2D(0, 0, 64, 64)]; }); });
  check(@"exercise.render.vertexAmplification", ^BOOL(NSString **r) {
    return renderOnce(r, ^(id<MTLRenderCommandEncoder> re) {
      if ([re respondsToSelector:@selector(setVertexAmplificationCount:viewMappings:)]) {
        MTLVertexAmplificationViewMapping map = {0, 0};
        [re setVertexAmplificationCount:1 viewMappings:&map];
      } }); });
  check(@"exercise.render.debugGroups_label", ^BOOL(NSString **r) {
    id<MTLTexture> t = makeRT(64, 64);
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    id<MTLRenderCommandEncoder> re = [cb renderCommandEncoderWithDescriptor:passFor(t)];
    re.label = @"probe-render-encoder";
    [re pushDebugGroup:@"g"]; [re insertDebugSignpost:@"s"]; [re popDebugGroup];
    if (RPS) [re setRenderPipelineState:RPS];
    [re drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
    [re endEncoding];
    BOOL ok = waitCB(cb);
    *r = [NSString stringWithFormat:@"label=%@ ok=%d", re.label, ok];
    return ok && !cb.error; });
  check(@"exercise.render.samplePositions", ^BOOL(NSString **r) {
    if (![D respondsToSelector:@selector(getDefaultSamplePositions:count:)]) {
      *r = @"selector absent"; return NO; }
    return renderOnce(r, ^(id<MTLRenderCommandEncoder> re) {
      if ([re respondsToSelector:@selector(setSamplePositions:count:)]) {
        MTLSamplePosition pos[1] = {{0.5, 0.5}};
        [(id)re setSamplePositions:pos count:1];
      } }); });
}

// ------------------------------------------------------ exercise: compute
static void exerciseCompute(void) {
  if (!section(@"exercise.compute.")) return;
  check(@"exercise.compute.dispatchThreadgroups_verify", ^BOOL(NSString **r) {
    if (!CPS) { *r = @"no compute pipeline"; return NO; }
    id<MTLBuffer> b = [D newBufferWithLength:4096 options:MTLResourceStorageModeShared];
    memset(b.contents, 0, 4096);
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    id<MTLComputeCommandEncoder> ce = [cb computeCommandEncoder];
    [ce setComputePipelineState:CPS];
    [ce setBuffer:b offset:0 atIndex:0];
    [ce dispatchThreadgroups:MTLSizeMake(16, 1, 1) threadsPerThreadgroup:MTLSizeMake(64, 1, 1)];
    [ce endEncoding];
    BOOL ok = waitCB(cb);
    uint32_t *v = b.contents;
    *r = [NSString stringWithFormat:@"ok=%d v100=%u err=%@", ok, v[100], cb.error.localizedDescription ?: @"-"];
    return ok && v[100] == 301 && !cb.error; });
  check(@"exercise.compute.dispatchThreads", ^BOOL(NSString **r) {
    if (!CPS) { *r = @"no compute pipeline"; return NO; }
    id<MTLBuffer> b = [D newBufferWithLength:4096 options:MTLResourceStorageModeShared];
    memset(b.contents, 0, 4096);
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    id<MTLComputeCommandEncoder> ce = [cb computeCommandEncoder];
    [ce setComputePipelineState:CPS];
    [ce setBuffer:b offset:0 atIndex:0];
    [ce dispatchThreads:MTLSizeMake(1024, 1, 1) threadsPerThreadgroup:MTLSizeMake(64, 1, 1)];
    [ce endEncoding];
    BOOL ok = waitCB(cb);
    uint32_t *v = b.contents;
    *r = [NSString stringWithFormat:@"ok=%d v1023=%u", ok, v[1023]];
    return ok && v[1023] == 3070; });
  check(@"exercise.compute.dispatchIndirect", ^BOOL(NSString **r) {
    if (!CPS) { *r = @"no compute pipeline"; return NO; }
    MTLDispatchThreadgroupsIndirectArguments args = {16, 1, 1};
    id<MTLBuffer> ab = [D newBufferWithBytes:&args length:sizeof(args) options:MTLResourceStorageModeShared];
    id<MTLBuffer> b = [D newBufferWithLength:4096 options:MTLResourceStorageModeShared];
    memset(b.contents, 0, 4096);
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    id<MTLComputeCommandEncoder> ce = [cb computeCommandEncoder];
    [ce setComputePipelineState:CPS];
    [ce setBuffer:b offset:0 atIndex:0];
    [ce dispatchThreadgroupsWithIndirectBuffer:ab indirectBufferOffset:0
                        threadsPerThreadgroup:MTLSizeMake(64, 1, 1)];
    [ce endEncoding];
    BOOL ok = waitCB(cb);
    uint32_t *v = b.contents;
    *r = [NSString stringWithFormat:@"ok=%d v100=%u err=%@", ok, v[100], cb.error.localizedDescription ?: @"-"];
    return ok && v[100] == 301; });
  check(@"exercise.compute.setTexture_sampler_bytes_threadgroupMemory", ^BOOL(NSString **r) {
    if (!CPS) { *r = @"no compute pipeline"; return NO; }
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    MTLComputePassDescriptor *cp = [MTLComputePassDescriptor computePassDescriptor];
    id<MTLComputeCommandEncoder> ce = [cb computeCommandEncoderWithDescriptor:cp];
    [ce setComputePipelineState:CPS];
    [ce setBuffer:BUF offset:0 atIndex:0];
    [ce setBufferOffset:16 atIndex:0];
    float v[4] = {0, 0, 0, 0};
    [ce setBytes:v length:sizeof(v) atIndex:1];
    [ce setTexture:TEX atIndex:0];
    [ce setSamplerState:SAMP atIndex:0];
    [ce setSamplerState:SAMP lodMinClamp:0 lodMaxClamp:4 atIndex:1];
    [ce setThreadgroupMemoryLength:1024 atIndex:0];
    [ce dispatchThreadgroups:MTLSizeMake(1, 1, 1) threadsPerThreadgroup:MTLSizeMake(64, 1, 1)];
    [ce endEncoding];
    BOOL ok = waitCB(cb);
    *r = [NSString stringWithFormat:@"ok=%d err=%@", ok, cb.error.localizedDescription ?: @"-"];
    return ok && !cb.error; });
  check(@"exercise.compute.setArrays", ^BOOL(NSString **r) {
    if (!CPS) { *r = @"no compute pipeline"; return NO; }
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    id<MTLComputeCommandEncoder> ce = [cb computeCommandEncoder];
    [ce setComputePipelineState:CPS];
    id<MTLBuffer> bufs[1] = {BUF}; NSUInteger offs[1] = {0};
    [ce setBuffers:bufs offsets:offs withRange:NSMakeRange(0, 1)];
    id<MTLTexture> texs[1] = {TEX};
    [ce setTextures:texs withRange:NSMakeRange(0, 1)];
    id<MTLSamplerState> samps[1] = {SAMP};
    [ce setSamplerStates:samps withRange:NSMakeRange(0, 1)];
    float lod[1] = {0};
    [ce setSamplerStates:samps lodMinClamps:lod lodMaxClamps:lod withRange:NSMakeRange(0, 1)];
    [ce dispatchThreadgroups:MTLSizeMake(1, 1, 1) threadsPerThreadgroup:MTLSizeMake(64, 1, 1)];
    [ce endEncoding];
    BOOL ok = waitCB(cb);
    *r = [NSString stringWithFormat:@"ok=%d err=%@", ok, cb.error.localizedDescription ?: @"-"];
    return ok && !cb.error; });
  check(@"exercise.compute.memoryBarrier_useResource_useHeap_fence", ^BOOL(NSString **r) {
    if (!CPS) { *r = @"no compute pipeline"; return NO; }
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    id<MTLComputeCommandEncoder> ce = [cb computeCommandEncoder];
    [ce setComputePipelineState:CPS];
    [ce setBuffer:BUF offset:0 atIndex:0];
    [ce useResource:BUF usage:MTLResourceUsageWrite];
    id<MTLResource> res[1] = {TEX};
    [ce useResources:res count:1 usage:MTLResourceUsageRead];
    if (HEAP) [ce useHeap:HEAP];
    [ce dispatchThreadgroups:MTLSizeMake(1, 1, 1) threadsPerThreadgroup:MTLSizeMake(64, 1, 1)];
    [ce memoryBarrierWithScope:MTLBarrierScopeBuffers];
    [ce memoryBarrierWithResources:res count:1];
    if (FENCE) { [ce updateFence:FENCE]; [ce waitForFence:FENCE]; }
    [ce endEncoding];
    BOOL ok = waitCB(cb);
    *r = [NSString stringWithFormat:@"ok=%d err=%@", ok, cb.error.localizedDescription ?: @"-"];
    return ok && !cb.error; });
  check(@"exercise.compute.executeCommandsInBuffer_ICB", ^BOOL(NSString **r) {
    if (!ICB || !CPS) { *r = @"no ICB/pipeline"; return NO; }
    id<MTLIndirectComputeCommand> cmd = [ICB indirectComputeCommandAtIndex:1];
    if (!cmd) { *r = @"nil indirect compute command"; return NO; }
    [cmd setComputePipelineState:CPS];
    [cmd setKernelBuffer:BUF offset:0 atIndex:0];
    [cmd concurrentDispatchThreadgroups:MTLSizeMake(1, 1, 1) threadsPerThreadgroup:MTLSizeMake(64, 1, 1)];
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    id<MTLComputeCommandEncoder> ce = [cb computeCommandEncoder];
    [ce executeCommandsInBuffer:ICB withRange:NSMakeRange(1, 1)];
    [ce endEncoding];
    BOOL ok = waitCB(cb);
    *r = [NSString stringWithFormat:@"ok=%d err=%@", ok, cb.error.localizedDescription ?: @"-"];
    return ok && !cb.error; });
  check(@"exercise.compute.debugGroups_label_stageIn", ^BOOL(NSString **r) {
    if (!CPS) { *r = @"no compute pipeline"; return NO; }
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    id<MTLComputeCommandEncoder> ce = [cb computeCommandEncoder];
    ce.label = @"probe-compute-encoder";
    [ce pushDebugGroup:@"g"]; [ce insertDebugSignpost:@"s"]; [ce popDebugGroup];
    if ([ce respondsToSelector:@selector(setStageInRegion:)])
      [(id)ce setStageInRegion:MTLRegionMake2D(0, 0, 64, 64)];
    [ce setComputePipelineState:CPS];
    [ce setBuffer:BUF offset:0 atIndex:0];
    [ce dispatchThreadgroups:MTLSizeMake(1, 1, 1) threadsPerThreadgroup:MTLSizeMake(64, 1, 1)];
    [ce endEncoding];
    BOOL ok = waitCB(cb);
    *r = [NSString stringWithFormat:@"label=%@ ok=%d", ce.label, ok];
    return ok && !cb.error; });
}

// --------------------------------------------------------- exercise: blit
static void exerciseBlit(void) {
  if (!section(@"exercise.blit.")) return;
  check(@"exercise.blit.copyBufferToBuffer_verify", ^BOOL(NSString **r) {
    id<MTLBuffer> src = [D newBufferWithLength:4096 options:MTLResourceStorageModeShared];
    id<MTLBuffer> dst = [D newBufferWithLength:4096 options:MTLResourceStorageModeShared];
    memset(src.contents, 0xab, 4096); memset(dst.contents, 0, 4096);
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    id<MTLBlitCommandEncoder> be = [cb blitCommandEncoder];
    [be copyFromBuffer:src sourceOffset:0 toBuffer:dst destinationOffset:0 size:4096];
    [be endEncoding];
    BOOL ok = waitCB(cb);
    uint8_t *v = dst.contents;
    *r = [NSString stringWithFormat:@"ok=%d dst[0]=%02x dst[4095]=%02x err=%@", ok, v[0], v[4095],
          cb.error.localizedDescription ?: @"-"];
    return ok && v[0] == 0xab && v[4095] == 0xab && !cb.error; });
  check(@"exercise.blit.fillBuffer_verify", ^BOOL(NSString **r) {
    id<MTLBuffer> b = [D newBufferWithLength:4096 options:MTLResourceStorageModeShared];
    memset(b.contents, 0, 4096);
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    id<MTLBlitCommandEncoder> be = [cb blitCommandEncoder];
    [be fillBuffer:b range:NSMakeRange(0, 4096) value:0xcd];
    [be endEncoding];
    BOOL ok = waitCB(cb);
    uint8_t *v = b.contents;
    *r = [NSString stringWithFormat:@"ok=%d v[0]=%02x v[4095]=%02x", ok, v[0], v[4095]];
    return ok && v[0] == 0xcd && v[4095] == 0xcd; });
  check(@"exercise.blit.copyBufferToTexture_textureToBuffer", ^BOOL(NSString **r) {
    id<MTLTexture> t = makeTex(MTLPixelFormatRGBA8Unorm, 64, 64, MTLTextureUsageShaderRead | MTLTextureUsageShaderWrite);
    id<MTLBuffer> src = [D newBufferWithLength:64 * 64 * 4 options:MTLResourceStorageModeShared];
    id<MTLBuffer> dst = [D newBufferWithLength:64 * 64 * 4 options:MTLResourceStorageModeShared];
    memset(src.contents, 0x11, 64 * 64 * 4); memset(dst.contents, 0, 64 * 64 * 4);
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    id<MTLBlitCommandEncoder> be = [cb blitCommandEncoder];
    [be copyFromBuffer:src sourceOffset:0 sourceBytesPerRow:256 sourceBytesPerImage:64 * 64 * 4
            sourceSize:MTLSizeMake(64, 64, 1) toTexture:t destinationSlice:0 destinationLevel:0
     destinationOrigin:MTLOriginMake(0, 0, 0)];
    [be copyFromTexture:t sourceSlice:0 sourceLevel:0 sourceOrigin:MTLOriginMake(0, 0, 0)
             sourceSize:MTLSizeMake(64, 64, 1) toBuffer:dst destinationOffset:0
    destinationBytesPerRow:256 destinationBytesPerImage:64 * 64 * 4];
    [be endEncoding];
    BOOL ok = waitCB(cb);
    uint8_t *v = dst.contents;
    *r = [NSString stringWithFormat:@"ok=%d dst[0]=%02x err=%@", ok, v[0], cb.error.localizedDescription ?: @"-"];
    return ok && v[0] == 0x11 && !cb.error; });
  check(@"exercise.blit.copyTextureToTexture", ^BOOL(NSString **r) {
    id<MTLTexture> a = makeTex(MTLPixelFormatRGBA8Unorm, 64, 64, MTLTextureUsageShaderRead | MTLTextureUsageShaderWrite);
    id<MTLTexture> b = makeTex(MTLPixelFormatRGBA8Unorm, 64, 64, MTLTextureUsageShaderRead | MTLTextureUsageShaderWrite);
    uint8_t px[64 * 64 * 4]; memset(px, 0x22, sizeof(px));
    [a replaceRegion:MTLRegionMake2D(0, 0, 64, 64) mipmapLevel:0 withBytes:px bytesPerRow:256];
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    id<MTLBlitCommandEncoder> be = [cb blitCommandEncoder];
    [be copyFromTexture:a toTexture:b];
    [be copyFromTexture:a sourceSlice:0 sourceLevel:0 sourceOrigin:MTLOriginMake(0, 0, 0)
             sourceSize:MTLSizeMake(32, 32, 1) toTexture:b destinationSlice:0 destinationLevel:0
     destinationOrigin:MTLOriginMake(0, 0, 0)];
    [be endEncoding];
    BOOL ok = waitCB(cb);
    uint8_t out[4] = {0, 0, 0, 0};
    [b getBytes:out bytesPerRow:4 fromRegion:MTLRegionMake2D(0, 0, 1, 1) mipmapLevel:0];
    *r = [NSString stringWithFormat:@"ok=%d px=%02x err=%@", ok, out[0], cb.error.localizedDescription ?: @"-"];
    return ok && out[0] == 0x22 && !cb.error; });
  check(@"exercise.blit.generateMipmaps", ^BOOL(NSString **r) {
    MTLTextureDescriptor *td = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA8Unorm width:64 height:64 mipmapped:YES];
    td.usage = MTLTextureUsageShaderRead | MTLTextureUsageShaderWrite; td.storageMode = MTLStorageModeShared;
    id<MTLTexture> t = [D newTextureWithDescriptor:td];
    if (!t) { *r = @"mip texture nil"; return NO; }
    uint8_t px[64 * 64 * 4]; memset(px, 0x33, sizeof(px));
    [t replaceRegion:MTLRegionMake2D(0, 0, 64, 64) mipmapLevel:0 withBytes:px bytesPerRow:256];
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    id<MTLBlitCommandEncoder> be = [cb blitCommandEncoder];
    [be generateMipmapsForTexture:t];
    [be endEncoding];
    BOOL ok = waitCB(cb);
    uint8_t out[4] = {0, 0, 0, 0};
    [t getBytes:out bytesPerRow:4 fromRegion:MTLRegionMake2D(0, 0, 1, 1) mipmapLevel:6];
    *r = [NSString stringWithFormat:@"ok=%d mip6 px=%02x err=%@", ok, out[0], cb.error.localizedDescription ?: @"-"];
    return ok && out[0] == 0x33 && !cb.error; });
  check(@"exercise.blit.optimizeContents", ^BOOL(NSString **r) {
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    id<MTLBlitCommandEncoder> be = [cb blitCommandEncoder];
    [be optimizeContentsForGPUAccess:TEX];
    [be optimizeContentsForCPUAccess:TEX];
    [be optimizeContentsForGPUAccess:TEX slice:0 level:0];
    [be optimizeContentsForCPUAccess:TEX slice:0 level:0];
    [be endEncoding];
    BOOL ok = waitCB(cb);
    *r = [NSString stringWithFormat:@"ok=%d err=%@", ok, cb.error.localizedDescription ?: @"-"];
    return ok && !cb.error; });
  check(@"exercise.blit.synchronizeResource_texture", ^BOOL(NSString **r) {
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    id<MTLBlitCommandEncoder> be = [cb blitCommandEncoder];
    BOOL resp = [be respondsToSelector:@selector(synchronizeResource:)];
    if (resp) { ((void (*)(id, SEL, id))objc_msgSend)(be, @selector(synchronizeResource:), TEX);
                ((void (*)(id, SEL, id, NSUInteger, NSUInteger))objc_msgSend)(be, @selector(synchronizeTexture:slice:level:), TEX, 0, 0); }
    [be endEncoding];
    BOOL ok = waitCB(cb);
    *r = [NSString stringWithFormat:@"responds=%d ok=%d err=%@ (managed-storage sync, macOS-only API)",
          resp, ok, cb.error.localizedDescription ?: @"-"];
    return resp && ok && !cb.error; });
  check(@"exercise.blit.fence_useResource", ^BOOL(NSString **r) {
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    id<MTLBlitCommandEncoder> be = [cb blitCommandEncoder];
    if (FENCE) { [be updateFence:FENCE]; [be waitForFence:FENCE]; }
    if ([be respondsToSelector:@selector(useResource:usage:)])
      [(id)be useResource:BUF usage:MTLResourceUsageRead];
    [be endEncoding];
    BOOL ok = waitCB(cb);
    *r = [NSString stringWithFormat:@"ok=%d err=%@", ok, cb.error.localizedDescription ?: @"-"];
    return ok && !cb.error; });
  check(@"exercise.blit.reset_copyIndirectCommandBuffer", ^BOOL(NSString **r) {
    if (!ICB) { *r = @"no ICB"; return NO; }
    MTLIndirectCommandBufferDescriptor *icd = [MTLIndirectCommandBufferDescriptor new];
    icd.commandTypes = MTLIndirectCommandTypeDraw; icd.inheritBuffers = NO; icd.inheritPipelineState = NO;
    icd.maxVertexBufferBindCount = 1; icd.maxFragmentBufferBindCount = 1;
    id<MTLIndirectCommandBuffer> dst = [D newIndirectCommandBufferWithDescriptor:icd maxCommandCount:4
                                                                          options:MTLResourceStorageModeShared];
    if (!dst) { *r = @"dst ICB nil"; return NO; }
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    id<MTLBlitCommandEncoder> be = [cb blitCommandEncoder];
    [be copyIndirectCommandBuffer:ICB sourceRange:NSMakeRange(0, 1) destination:dst destinationIndex:0];
    [be resetCommandsInBuffer:dst withRange:NSMakeRange(0, 1)];
    [be endEncoding];
    BOOL ok = waitCB(cb);
    *r = [NSString stringWithFormat:@"ok=%d err=%@", ok, cb.error.localizedDescription ?: @"-"];
    return ok && !cb.error; });
  check(@"exercise.blit.debugGroups_label", ^BOOL(NSString **r) {
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    MTLBlitPassDescriptor *bp = [MTLBlitPassDescriptor blitPassDescriptor];
    id<MTLBlitCommandEncoder> be = [cb blitCommandEncoderWithDescriptor:bp];
    be.label = @"probe-blit-encoder";
    [be pushDebugGroup:@"g"]; [be insertDebugSignpost:@"s"]; [be popDebugGroup];
    [be endEncoding];
    BOOL ok = waitCB(cb);
    *r = [NSString stringWithFormat:@"label=%@ ok=%d", be.label, ok];
    return ok && !cb.error; });
}

// --------------------------------------------------------------- IOSurface
static IOSurfaceRef SURF;
static void iosurfaceChecks(void) {
  if (!section(@"iosurface.")) return;
  check(@"iosurface.create_BGRA", ^BOOL(NSString **r) {
    NSDictionary *props = @{
      (id)kIOSurfaceWidth: @64, (id)kIOSurfaceHeight: @64,
      (id)kIOSurfaceBytesPerElement: @4, (id)kIOSurfaceBytesPerRow: @(64 * 4),
      (id)kIOSurfacePixelFormat: @(0x42475241), // 'BGRA'
      (id)kIOSurfaceAllocSize: @(64 * 64 * 4)};
    SURF = IOSurfaceCreate((CFDictionaryRef)props);
    *r = SURF ? [NSString stringWithFormat:@"id=%u alloc=%zu", IOSurfaceGetID(SURF),
                 IOSurfaceGetAllocSize(SURF)] : @"nil";
    return SURF != NULL; });
  check(@"iosurface.getters", ^BOOL(NSString **r) {
    if (!SURF) { *r = @"no surface"; return NO; }
    *r = [NSString stringWithFormat:@"%zux%zu bpe=%zu bpr=%zu fmt=%08x planes=%zu elem=%zux%zu base=%@",
          IOSurfaceGetWidth(SURF), IOSurfaceGetHeight(SURF), IOSurfaceGetBytesPerElement(SURF),
          IOSurfaceGetBytesPerRow(SURF), IOSurfaceGetPixelFormat(SURF), IOSurfaceGetPlaneCount(SURF),
          IOSurfaceGetElementWidth(SURF), IOSurfaceGetElementHeight(SURF),
          IOSurfaceGetBaseAddress(SURF) ? @"yes" : @"no"];
    return IOSurfaceGetWidth(SURF) == 64 && IOSurfaceGetHeight(SURF) == 64; });
  check(@"iosurface.lock_write_unlock_seed", ^BOOL(NSString **r) {
    if (!SURF) { *r = @"no surface"; return NO; }
    uint32_t seedBefore = IOSurfaceGetSeed(SURF);
    uint32_t seedLock = 0, seedUnlock = 0;
    kern_return_t kr1 = IOSurfaceLock(SURF, 0, &seedLock);
    uint8_t *p = IOSurfaceGetBaseAddress(SURF);
    if (p) { p[0] = 0x44; p[1] = 0x55; p[2] = 0x66; p[3] = 0xff; }
    kern_return_t kr2 = IOSurfaceUnlock(SURF, 0, &seedUnlock);
    uint32_t seedAfter = IOSurfaceGetSeed(SURF);
    *r = [NSString stringWithFormat:@"lock=%d unlock=%d seed %u->lock %u->unlock %u->after %u",
          kr1, kr2, seedBefore, seedLock, seedUnlock, seedAfter];
    return kr1 == KERN_SUCCESS && kr2 == KERN_SUCCESS && p != NULL; });
  check(@"iosurface.lock_readOnly", ^BOOL(NSString **r) {
    if (!SURF) { *r = @"no surface"; return NO; }
    kern_return_t kr1 = IOSurfaceLock(SURF, kIOSurfaceLockReadOnly, NULL);
    uint8_t *p = IOSurfaceGetBaseAddress(SURF);
    uint8_t v = p ? p[0] : 0;
    kern_return_t kr2 = IOSurfaceUnlock(SURF, kIOSurfaceLockReadOnly, NULL);
    *r = [NSString stringWithFormat:@"lockRO=%d unlockRO=%d byte0=%02x", kr1, kr2, v];
    return kr1 == KERN_SUCCESS && kr2 == KERN_SUCCESS && v == 0x44; });
  check(@"iosurface.planeGetters", ^BOOL(NSString **r) {
    if (!SURF) { *r = @"no surface"; return NO; }
    *r = [NSString stringWithFormat:@"plane0 %zux%zu bpe=%zu bpr=%zu elem=%zux%zu comps=%zu base=%@",
          IOSurfaceGetWidthOfPlane(SURF, 0), IOSurfaceGetHeightOfPlane(SURF, 0),
          IOSurfaceGetBytesPerElementOfPlane(SURF, 0), IOSurfaceGetBytesPerRowOfPlane(SURF, 0),
          IOSurfaceGetElementWidthOfPlane(SURF, 0), IOSurfaceGetElementHeightOfPlane(SURF, 0),
          IOSurfaceGetNumberOfComponentsOfPlane(SURF, 0),
          IOSurfaceGetBaseAddressOfPlane(SURF, 0) ? @"yes" : @"no"];
    return IOSurfaceGetWidthOfPlane(SURF, 0) == 64; });
  check(@"iosurface.componentGetters", ^BOOL(NSString **r) {
    if (!SURF) { *r = @"no surface"; return NO; }
    *r = [NSString stringWithFormat:@"comp0 name=%d type=%d range=%d bits=%zu offset=%zu subsampling=%d",
          (int)IOSurfaceGetNameOfComponentOfPlane(SURF, 0, 0),
          (int)IOSurfaceGetTypeOfComponentOfPlane(SURF, 0, 0),
          (int)IOSurfaceGetRangeOfComponentOfPlane(SURF, 0, 0),
          IOSurfaceGetBitDepthOfComponentOfPlane(SURF, 0, 0),
          IOSurfaceGetBitOffsetOfComponentOfPlane(SURF, 0, 0),
          (int)IOSurfaceGetSubsampling(SURF)];
    return YES; });
  check(@"iosurface.setValue_copyValue_removeValue", ^BOOL(NSString **r) {
    if (!SURF) { *r = @"no surface"; return NO; }
    IOSurfaceSetValue(SURF, CFSTR("probe-key"), CFSTR("probe-value"));
    CFTypeRef v = IOSurfaceCopyValue(SURF, CFSTR("probe-key"));
    NSString *s = v ? (__bridge NSString *)v : nil;
    IOSurfaceRemoveValue(SURF, CFSTR("probe-key"));
    CFTypeRef v2 = IOSurfaceCopyValue(SURF, CFSTR("probe-key"));
    *r = [NSString stringWithFormat:@"set/get=%@ afterRemove=%@", s ?: @"nil", v2 ? @"present" : @"nil"];
    if (v) CFRelease(v); if (v2) CFRelease(v2);
    return [s isEqualToString:@"probe-value"] && v2 == NULL; });
  check(@"iosurface.setValues_copyAllValues", ^BOOL(NSString **r) {
    if (!SURF) { *r = @"no surface"; return NO; }
    IOSurfaceSetValues(SURF, (CFDictionaryRef)@{@"probe-a": @1, @"probe-b": @"two"});
    CFDictionaryRef all = IOSurfaceCopyAllValues(SURF);
    NSUInteger n = all ? CFDictionaryGetCount(all) : 0;
    *r = [NSString stringWithFormat:@"allValues count=%lu", (unsigned long)n];
    if (all) CFRelease(all);
    return n >= 2; });
  check(@"iosurface.lookupByID", ^BOOL(NSString **r) {
    if (!SURF) { *r = @"no surface"; return NO; }
    IOSurfaceRef s2 = IOSurfaceLookup(IOSurfaceGetID(SURF));
    *r = s2 ? [NSString stringWithFormat:@"looked up id=%u %zux%zu", IOSurfaceGetID(s2),
               IOSurfaceGetWidth(s2), IOSurfaceGetHeight(s2)] : @"nil";
    if (s2) CFRelease(s2);
    return s2 != NULL; });
  check(@"iosurface.machPort_roundtrip", ^BOOL(NSString **r) {
    if (!SURF) { *r = @"no surface"; return NO; }
    mach_port_t port = IOSurfaceCreateMachPort(SURF);
    if (port == MACH_PORT_NULL) { *r = @"null mach port"; return NO; }
    IOSurfaceRef s2 = IOSurfaceLookupFromMachPort(port);
    *r = s2 ? [NSString stringWithFormat:@"port=%u id=%u", port, IOSurfaceGetID(s2)] : @"lookup nil";
    if (s2) CFRelease(s2);
    mach_port_deallocate(mach_task_self(), port);
    return s2 != NULL; });
  check(@"iosurface.useCount_isInUse", ^BOOL(NSString **r) {
    if (!SURF) { *r = @"no surface"; return NO; }
    int32_t before = IOSurfaceGetUseCount(SURF);
    IOSurfaceIncrementUseCount(SURF);
    int32_t during = IOSurfaceGetUseCount(SURF);
    BOOL inUse = IOSurfaceIsInUse(SURF);
    IOSurfaceDecrementUseCount(SURF);
    int32_t after = IOSurfaceGetUseCount(SURF);
    *r = [NSString stringWithFormat:@"useCount %d->%d->%d isInUse=%d", before, during, after, inUse];
    return during == before + 1 && after == before; });
  check(@"iosurface.propertyMaximum_alignment", ^BOOL(NSString **r) {
    size_t mx = IOSurfaceGetPropertyMaximum(kIOSurfaceWidth);
    size_t al = IOSurfaceGetPropertyAlignment(kIOSurfaceBytesPerRow);
    size_t aligned = IOSurfaceAlignProperty(kIOSurfaceBytesPerRow, 255);
    *r = [NSString stringWithFormat:@"maxWidth=%zu bprAlign=%zu align(255)=%zu", mx, al, aligned];
    return mx > 0; });
  check(@"iosurface.allowsPixelSizeCasting_typeID", ^BOOL(NSString **r) {
    if (!SURF) { *r = @"no surface"; return NO; }
    *r = [NSString stringWithFormat:@"casting=%d typeID=%lu cfType=%lu",
          IOSurfaceAllowsPixelSizeCasting(SURF), (unsigned long)IOSurfaceGetTypeID(),
          (unsigned long)CFGetTypeID(SURF)];
    return CFGetTypeID(SURF) == IOSurfaceGetTypeID(); });
  check(@"iosurface.create_NV12_420v", ^BOOL(NSString **r) {
    NSDictionary *plane0 = @{(id)kIOSurfacePlaneWidth: @64, (id)kIOSurfacePlaneHeight: @64,
      (id)kIOSurfacePlaneBytesPerElement: @1, (id)kIOSurfacePlaneBytesPerRow: @64,
      (id)kIOSurfacePlaneOffset: @0, (id)kIOSurfacePlaneSize: @(64 * 64)};
    NSDictionary *plane1 = @{(id)kIOSurfacePlaneWidth: @32, (id)kIOSurfacePlaneHeight: @32,
      (id)kIOSurfacePlaneBytesPerElement: @2, (id)kIOSurfacePlaneBytesPerRow: @64,
      (id)kIOSurfacePlaneOffset: @(64 * 64), (id)kIOSurfacePlaneSize: @(32 * 64)};
    NSDictionary *props = @{(id)kIOSurfaceWidth: @64, (id)kIOSurfaceHeight: @64,
      (id)kIOSurfacePixelFormat: @(0x34323076), // '420v'
      (id)kIOSurfaceAllocSize: @(64 * 64 + 32 * 64),
      (id)kIOSurfacePlaneInfo: @[plane0, plane1]};
    IOSurfaceRef s = IOSurfaceCreate((CFDictionaryRef)props);
    *r = s ? [NSString stringWithFormat:@"planes=%zu fmt=%08x", IOSurfaceGetPlaneCount(s),
              IOSurfaceGetPixelFormat(s)] : @"nil";
    BOOL ok = s != NULL;
    if (s) CFRelease(s);
    return ok; });
  check(@"iosurface.metalTextureFromSurface_render_readback", ^BOOL(NSString **r) {
    if (!SURF) { *r = @"no surface"; return NO; }
    MTLTextureDescriptor *td = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatBGRA8Unorm width:64 height:64 mipmapped:NO];
    td.usage = MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead;
    td.storageMode = MTLStorageModeShared;
    id<MTLTexture> t = [D newTextureWithDescriptor:td iosurface:SURF plane:0];
    if (!t) { *r = @"texture from IOSurface nil"; return NO; }
    MTLRenderPassDescriptor *rp = [MTLRenderPassDescriptor renderPassDescriptor];
    rp.colorAttachments[0].texture = t;
    rp.colorAttachments[0].loadAction = MTLLoadActionClear;
    rp.colorAttachments[0].clearColor = MTLClearColorMake(0, 1, 0, 1); // green
    rp.colorAttachments[0].storeAction = MTLStoreActionStore;
    id<MTLCommandBuffer> cb = [Q commandBuffer];
    id<MTLRenderCommandEncoder> re = [cb renderCommandEncoderWithDescriptor:rp];
    [re endEncoding];
    BOOL ok = waitCB(cb);
    kern_return_t kr = IOSurfaceLock(SURF, kIOSurfaceLockReadOnly, NULL);
    uint8_t *p = IOSurfaceGetBaseAddress(SURF);
    // BGRA green = B0 G255 R0 A255
    *r = [NSString stringWithFormat:@"tex.iosurface=%@ ok=%d lock=%d px BGRA=%d,%d,%d,%d err=%@",
          t.iosurface ? @"yes" : @"no", ok, kr, p ? p[0] : -1, p ? p[1] : -1, p ? p[2] : -1, p ? p[3] : -1,
          cb.error.localizedDescription ?: @"-"];
    IOSurfaceUnlock(SURF, kIOSurfaceLockReadOnly, NULL);
    return ok && p && p[1] > 200 && p[0] < 60 && !cb.error; });
}

@protocol ProbeMetalLayer
- (void)setDevice:(id<MTLDevice>)d; - (id<MTLDevice>)device;
- (void)setPixelFormat:(MTLPixelFormat)f; - (MTLPixelFormat)pixelFormat;
- (void)setFramebufferOnly:(BOOL)v; - (BOOL)framebufferOnly;
- (void)setDrawableSize:(CGSize)s; - (CGSize)drawableSize;
- (id)nextDrawable;
@end
// ------------------------------------------------------------- framebuffer
// Safe only: IOKit registry matching + read-only properties, CAMetalLayer
// creation offscreen. No IOConnect selector calls, no mode/swap changes —
// those would disturb the live display (untestable from here, see docs).
static void framebufferChecks(void) {
  if (!section(@"framebuffer.")) return;
  void *iokit = dlopen("/System/Library/Frameworks/IOKit.framework/IOKit", RTLD_NOW);
  check(@"framebuffer.iokit_dlopen", ^BOOL(NSString **r) {
    *r = iokit ? @"loaded" : [NSString stringWithFormat:@"dlopen failed %s", dlerror()];
    return iokit != NULL; });
  if (iokit) {
    typedef CFMutableDictionaryRef (*MatchingFn)(const char *);
    typedef kern_return_t (*GetServicesFn)(mach_port_t, CFMutableDictionaryRef, io_iterator_t *);
    typedef io_object_t (*NextFn)(io_iterator_t);
    typedef kern_return_t (*ReleaseFn)(io_object_t);
    typedef kern_return_t (*GetNameFn)(io_object_t, char *);
    typedef kern_return_t (*CreatePropsFn)(io_registry_entry_t, CFMutableDictionaryRef *, CFAllocatorRef, uint32_t);
    MatchingFn matching = (MatchingFn)dlsym(iokit, "IOServiceMatching");
    GetServicesFn getServices = (GetServicesFn)dlsym(iokit, "IOServiceGetMatchingServices");
    NextFn next = (NextFn)dlsym(iokit, "IOIteratorNext");
    ReleaseFn release = (ReleaseFn)dlsym(iokit, "IOObjectRelease");
    GetNameFn getName = (GetNameFn)dlsym(iokit, "IORegistryEntryGetName");
    CreatePropsFn createProps = (CreatePropsFn)dlsym(iokit, "IORegistryEntryCreateCFProperties");
    const char *classes[] = {"IOMobileFramebuffer", "AppleCLCD", "AppleCLCD2",
                             "IOMobileFramebufferShim", "IOFramebuffer",
                             "AppleM2ScalerCSCDriver", "BoardGPU", "MiniIOSurface"};
    for (int i = 0; i < 8; i++) {
      const char *cls = classes[i];
      check([NSString stringWithFormat:@"framebuffer.iokit_match.%s", cls], ^BOOL(NSString **r) {
        if (!matching || !getServices || !next || !release) { *r = @"IOKit symbols missing"; return NO; }
        io_iterator_t it = 0;
        kern_return_t kr = getServices(0, matching(cls), &it);
        if (kr != KERN_SUCCESS) { *r = [NSString stringWithFormat:@"kr=%d", kr]; return NO; }
        int count = 0; NSMutableArray *names = [NSMutableArray array];
        io_object_t obj;
        while ((obj = next(it)) != 0) {
          count++;
          if (getName && names.count < 3) {
            char buf[128] = {0};
            if (getName(obj, buf) == KERN_SUCCESS) [names addObject:[NSString stringWithUTF8String:buf]];
          }
          release(obj);
        }
        release(it);
        *r = [NSString stringWithFormat:@"count=%d names=%@%@", count,
              [names componentsJoinedByString:@","],
              count ? @"" : @" (absent; IOMobileFramebuffer is this stack's display service)"];
        // Only IOMobileFramebuffer must exist; the rest are presence probes.
        return strcmp(cls, "IOMobileFramebuffer") ? YES : count > 0; });
    }
    check(@"framebuffer.iokit_properties_IOMobileFramebuffer", ^BOOL(NSString **r) {
      if (!matching || !getServices || !next || !release || !createProps) {
        *r = @"IOKit symbols missing"; return NO; }
      io_iterator_t it = 0;
      if (getServices(0, matching("IOMobileFramebuffer"), &it) != KERN_SUCCESS) {
        *r = @"match failed"; return NO; }
      io_object_t obj = next(it);
      if (!obj) { release(it); *r = @"no IOMobileFramebuffer service"; return NO; }
      CFMutableDictionaryRef props = NULL;
      kern_return_t kr = createProps(obj, &props, kCFAllocatorDefault, 0);
      NSUInteger n = props ? CFDictionaryGetCount(props) : 0;
      NSArray *keys = props ? [(__bridge NSDictionary *)props allKeys] : @[];
      *r = [NSString stringWithFormat:@"kr=%d props=%lu keys=%@", kr, (unsigned long)n,
            [[keys subarrayWithRange:NSMakeRange(0, MIN((NSUInteger)8, keys.count))]
              componentsJoinedByString:@","]];
      if (props) CFRelease(props);
      release(obj); release(it);
      return kr == KERN_SUCCESS && n > 0; });
  }
  check(@"framebuffer.CAMetalLayer_create_configure", ^BOOL(NSString **r) {
    void *qc = dlopen("/System/Library/Frameworks/QuartzCore.framework/QuartzCore", RTLD_NOW);
    if (!qc) { *r = [NSString stringWithFormat:@"QuartzCore dlopen failed %s", dlerror()]; return NO; }
    Class cls = NSClassFromString(@"CAMetalLayer");
    if (!cls) { *r = @"CAMetalLayer class absent"; return NO; }
    id<ProbeMetalLayer> layer = [[cls alloc] init];
    [layer setDevice:D];
    [layer setPixelFormat:MTLPixelFormatBGRA8Unorm];
    [layer setFramebufferOnly:YES];
    [layer setDrawableSize:CGSizeMake(64, 64)];
    *r = [NSString stringWithFormat:@"device=%@ fmt=%lu fbOnly=%d drawableSize=%.0fx%.0f",
          [[layer device] name], (unsigned long)[layer pixelFormat],
          (int)[layer framebufferOnly], [layer drawableSize].width, [layer drawableSize].height];
    return [layer device] == D; });
  check(@"framebuffer.CAMetalLayer_nextDrawable_offscreen", ^BOOL(NSString **r) {
    Class cls = NSClassFromString(@"CAMetalLayer");
    if (!cls) { *r = @"CAMetalLayer class absent"; return NO; }
    id<ProbeMetalLayer> layer = [[cls alloc] init];
    [layer setDevice:D];
    [layer setPixelFormat:MTLPixelFormatBGRA8Unorm];
    [layer setDrawableSize:CGSizeMake(64, 64)];
    id drawable = [layer nextDrawable];
    *r = drawable ? [NSString stringWithFormat:@"drawable tex=%@", [drawable performSelector:@selector(texture)] ? @"yes" : @"no"]
                  : @"nil offscreen (no window server surface)";
    return drawable != nil; });
  check(@"framebuffer.sysctl_hw_machine", ^BOOL(NSString **r) {
    char buf[64] = {0}; size_t len = sizeof(buf);
    int rc = sysctlbyname("hw.machine", buf, &len, NULL, 0);
    *r = [NSString stringWithFormat:@"hw.machine=%s rc=%d", buf, rc];
    return rc == 0 && buf[0]; });
}

// -------------------------------------------------------------------- main
int main(int argc, char **argv) {
  @autoreleasepool {
    if (argc > 1) FILTER = [NSString stringWithUTF8String:argv[1]];
    D = MTLCreateSystemDefaultDevice();
    if (!D) {
      emit(@"device.create", NO, @"no_metal_device (process name not whitelisted? run as gputest/Games)");
      printf("PROBE_SUMMARY pass=%d fail=%d total=%d\n", PASSN, FAILN, PASSN + FAILN);
      fflush(stdout);
      return 1;
    }
    setup();
    deviceChecks();
    pixelFormatChecks();
    queueChecks();
    bufferChecks();
    textureChecks();
    heapChecks();
    samplerChecks();
    eventChecks();
    libraryChecks();
    respondsChecks();
    exerciseRender();
    exerciseCompute();
    exerciseBlit();
    iosurfaceChecks();
    framebufferChecks();
    printf("PROBE_SUMMARY pass=%d fail=%d total=%d\n", PASSN, FAILN, PASSN + FAILN);
    fflush(stdout);
  }
  return FAILN ? 2 : 0;
}
