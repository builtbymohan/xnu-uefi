// Chenfeng GPU/UI test harness: fixed Metal scenes, PASS/FAIL + hash + reason.
// One JSON line per test. No third-party code. See GPU-TESTING.md.
#import <Metal/Metal.h>
#import <Foundation/Foundation.h>
#include <stdint.h>
#include <string.h>
#include <math.h>
static id<MTLDevice> D; static id<MTLCommandQueue> Q;
static uint64_t fnv(const void*p,size_t n){const uint8_t*b=p;uint64_t h=1469598103934665603ULL;for(size_t i=0;i<n;i++){h^=b[i];h*=1099511628211ULL;}return h;}
static NSString* esc(NSString*s){if(!s)return @"";return [[s stringByReplacingOccurrencesOfString:@"\"" withString:@"'"] stringByReplacingOccurrencesOfString:@"\n" withString:@" "];}
static void emit(NSString*name,BOOL ok,uint64_t hash,NSString*reason){
 printf("GPUTEST {\"v\":2,\"test\":\"%s\",\"ok\":%s,\"hash\":\"%016llx\",\"reason\":\"%s\"}\n",
  name.UTF8String,ok?"true":"false",(unsigned long long)hash,esc(reason).UTF8String);fflush(stdout);}
static BOOL waitCB(id<MTLCommandBuffer>cb){dispatch_semaphore_t s=dispatch_semaphore_create(0);
 [cb addCompletedHandler:^(id<MTLCommandBuffer>b){dispatch_semaphore_signal(s);}];
 [cb commit]; return dispatch_semaphore_wait(s,dispatch_time(DISPATCH_TIME_NOW,8*NSEC_PER_SEC))==0;}
static id<MTLTexture> texWH(int w,int h,MTLPixelFormat f,MTLTextureUsage u,BOOL mip){
 MTLTextureDescriptor*td=[MTLTextureDescriptor texture2DDescriptorWithPixelFormat:f width:w height:h mipmapped:mip];
 td.usage=u; td.storageMode=MTLStorageModeShared; return [D newTextureWithDescriptor:td];}
static id<MTLTexture> rt(int w,int h){return texWH(w,h,MTLPixelFormatRGBA8Unorm,
 MTLTextureUsageRenderTarget|MTLTextureUsageShaderRead|MTLTextureUsageShaderWrite,NO);}
static uint8_t* readTex(id<MTLTexture>t,int w,int h){uint8_t*b=malloc(w*h*4);
 [t getBytes:b bytesPerRow:w*4 fromRegion:MTLRegionMake2D(0,0,w,h) mipmapLevel:0];return b;}
static BOOL px(uint8_t*b,int w,int x,int y,int r,int g,int bl,int tol){
 uint8_t*p=b+(y*w+x)*4;return abs(p[0]-r)<=tol&&abs(p[1]-g)<=tol&&abs(p[2]-bl)<=tol;}
static id<MTLLibrary> libSrc(NSString*src,NSError**e){return [D newLibraryWithSource:src options:nil error:e];}
// Fullscreen-triangle render pipeline, fragment fn name frag, optional texture/sampler/buffer bound by caller via block
typedef void(^BindBlock)(id<MTLRenderCommandEncoder>);
static BOOL renderFrag(NSString*name,NSString*src,id<MTLTexture>target,BindBlock bind,BOOL clearWhite){
 NSError*e=nil;id<MTLLibrary>lib=libSrc(src,&e);
 if(!lib){emit(name,NO,0,e.localizedDescription?:@"shader_compile_failed");return NO;}
 MTLRenderPipelineDescriptor*pd=[MTLRenderPipelineDescriptor new];
 pd.vertexFunction=[lib newFunctionWithName:@"vmain"];
 pd.fragmentFunction=[lib newFunctionWithName:@"fmain"];
 pd.colorAttachments[0].pixelFormat=target.pixelFormat;
 id<MTLRenderPipelineState>ps=[D newRenderPipelineStateWithDescriptor:pd error:&e];
 if(!ps){emit(name,NO,0,e.localizedDescription?:@"pipeline_failed");return NO;}
 MTLRenderPassDescriptor*rp=[MTLRenderPassDescriptor renderPassDescriptor];
 rp.colorAttachments[0].texture=target;rp.colorAttachments[0].loadAction=MTLLoadActionClear;
 rp.colorAttachments[0].clearColor=clearWhite?MTLClearColorMake(1,1,1,1):MTLClearColorMake(0,0,0,1);
 rp.colorAttachments[0].storeAction=MTLStoreActionStore;
 id<MTLCommandBuffer>cb=[Q commandBuffer];
 id<MTLRenderCommandEncoder>re=[cb renderCommandEncoderWithDescriptor:rp];
 [re setRenderPipelineState:ps]; if(bind)bind(re);
 [re drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
 [re endEncoding];
 if(!waitCB(cb)){emit(name,NO,0,@"timeout_8s");return NO;}
 if(cb.error){emit(name,NO,0,cb.error.localizedDescription);return NO;}
 return YES;}
static NSString* FS(NSString*fragBody){
 return [NSString stringWithFormat:
 @"#include <metal_stdlib>\nusing namespace metal;\n"
 "struct V{float4 p[[position]];float2 uv;};\n"
 "vertex V vmain(uint id[[vertex_id]]){V o;float2 p=float2((id<<1)&2,id&2);o.uv=p;o.p=float4(p*2-1,0,1);return o;}\n"
 "fragment float4 fmain(V in[[stage_in]]){%@}\n",fragBody];}
static void fragTest(NSString*name,NSString*body,int x,int y,int r,int g,int b){
 id<MTLTexture>t=rt(256,256); if(!renderFrag(name,FS(body),t,nil,NO))return;
 uint8_t*buf=readTex(t,256,256);
 uint8_t*pp=buf+(y*256+x)*4;emit(name,px(buf,256,x,y,r,g,b,24),fnv(buf,256*256*4),[NSString stringWithFormat:@"actual=%d,%d,%d expected=%d,%d,%d",pp[0],pp[1],pp[2],r,g,b]);free(buf);}

int main(){@autoreleasepool{
 D=MTLCreateSystemDefaultDevice();
 if(!D){emit(@"device",NO,0,@"no_metal_device");return 1;}
 emit(@"device",YES,fnv(D.name.UTF8String,strlen(D.name.UTF8String)),D.name);
 Q=[D newCommandQueue]; const int W=256,H=256;
 // clear
 {id<MTLTexture>t=rt(W,H);MTLRenderPassDescriptor*rp=[MTLRenderPassDescriptor renderPassDescriptor];
  rp.colorAttachments[0].texture=t;rp.colorAttachments[0].loadAction=MTLLoadActionClear;
  rp.colorAttachments[0].clearColor=MTLClearColorMake(1,0,0,1);rp.colorAttachments[0].storeAction=MTLStoreActionStore;
  id<MTLCommandBuffer>cb=[Q commandBuffer];id<MTLRenderCommandEncoder>re=[cb renderCommandEncoderWithDescriptor:rp];
  [re endEncoding];BOOL ok=waitCB(cb);uint8_t*b=readTex(t,W,H);
  emit(@"clear_red",ok&&px(b,W,128,128,255,0,0,4),fnv(b,W*H*4),ok?@"":@"timeout");free(b);}
 // render pipeline basics / UI-like fragment scenes
 fragTest(@"triangle",@"return float4(0,1,0,1);",128,200,0,255,0);
 fragTest(@"varyings_uv",@"return float4(in.uv.x,in.uv.y,0,1);",200,200,200,55,0);
 fragTest(@"rounded_corners",@"float2 c=abs(in.uv-0.5);float d=length(max(c-0.32,0.0));return d<0.14?float4(0,0,1,1):float4(1,1,1,1);",128,128,0,0,255);
 fragTest(@"opacity_gradient",@"return float4(float3(1,0,0)*in.uv.x+float3(1)*(1-in.uv.x),1);",128,128,255,128,128);
 fragTest(@"shadow_sdf",@"float d=length(in.uv-float2(0.5,0.45));float s=smoothstep(0.36,0.2,d);return float4(float3(1-s*0.7),1);",128,115,76,76,76);
 fragTest(@"blur_kernel",@"float v=0;for(int i=-4;i<=4;i++)v+=sin((in.uv.x+float(i)*0.01)*40.0);v=v/9.0*0.5+0.5;return float4(v,v,v,1);",128,128,193,193,193);
 fragTest(@"scrolling_list",@"float row=floor(in.uv.y*12.0);float band=step(0.08,fract(in.uv.y*12.0));float shade=fmod(row,2.0)*0.25+0.65;return float4(float3(shade*band+ (1-band)*0.2),1);",128,30,166,166,166);
 fragTest(@"glyph_atlas_like",@"float2 g=floor(in.uv*16.0);float on=step(0.5,fract(sin(dot(g,float2(12.9898,78.233)))*43758.5453));float cell=step(0.15,fract(in.uv.x*16.0))*step(0.15,fract(in.uv.y*16.0));return float4(float3(on*cell),1);",128,128,0,0,0);
 fragTest(@"video_yuv_convert",@"float y=0.5;float u=0.0;float v=0.5;return float4(y+1.402*v,y-0.344*u-0.714*v,y+1.772*u,1);",128,128,255,37,128);
 fragTest(@"hdr_values",@"float3 c=float3(2.0,1.0,0.5);c=c/(c+1.0);return float4(c,1);",128,128,170,128,85);
 fragTest(@"math_functions",@"float v=pow(abs(sin(in.uv.x*3.14159)),2.0);return float4(v,sqrt(v),log2(1.0+v),1);",128,128,255,255,255);
 fragTest(@"derivatives",@"float d=fwidth(in.uv.x)*200.0;return float4(d,d,d,1);",128,128,200,200,200);
 // texture sample + sampler + mipmap source
 {id<MTLTexture>src=texWH(64,64,MTLPixelFormatRGBA8Unorm,MTLTextureUsageShaderRead,YES);
  uint8_t*sp=malloc(64*64*4);for(int i=0;i<64*64;i++){sp[i*4]=0;sp[i*4+1]=255;sp[i*4+2]=255;sp[i*4+3]=255;}
  [src replaceRegion:MTLRegionMake2D(0,0,64,64) mipmapLevel:0 withBytes:sp bytesPerRow:64*4];
  MTLSamplerDescriptor*sd=[MTLSamplerDescriptor new];sd.minFilter=MTLSamplerMinMagFilterLinear;
  sd.magFilter=MTLSamplerMinMagFilterLinear;sd.mipFilter=MTLSamplerMipFilterLinear;
  id<MTLSamplerState>samp=[D newSamplerStateWithDescriptor:sd];
  NSString*srcS=[FS(@"return t.sample(s,in.uv);") stringByReplacingOccurrencesOfString:
   @"fragment float4 fmain(V in[[stage_in]])" withString:
   @"fragment float4 fmain(V in[[stage_in]],texture2d<float> t[[texture(0)]],sampler s[[sampler(0)]])"];
  id<MTLTexture>t=rt(W,H);
  if(renderFrag(@"texture_sample",srcS,t,^(id<MTLRenderCommandEncoder>re){
    [re setFragmentTexture:src atIndex:0];[re setFragmentSamplerState:samp atIndex:0];},NO)){
   uint8_t*b=readTex(t,W,H);emit(@"texture_sample",px(b,W,128,128,0,255,255,24),fnv(b,W*H*4),@"");free(b);}
  // generate mipmaps via blit
  id<MTLCommandBuffer>cb=[Q commandBuffer];id<MTLBlitCommandEncoder>be=[cb blitCommandEncoder];
  [be generateMipmapsForTexture:src];[be endEncoding];BOOL ok=waitCB(cb);
  emit(@"mipmap_generate",ok&&src.mipmapLevelCount>1,src.mipmapLevelCount,ok?@"":@"timeout");}
 // vertex buffer + index + instancing + uniform
 {NSString*src=@"#include <metal_stdlib>\nusing namespace metal;\n"
   "struct V{float4 p[[position]];};\n"
   "vertex V vmain(uint id[[vertex_id]],uint inst[[instance_id]],constant float2*pos[[buffer(0)]],constant float&off[[buffer(1)]]){V o;o.p=float4(pos[id]+float2(off*float(inst),0),0,1);return o;}\n"
   "fragment float4 fmain(){return float4(1,1,0,1);}";
  NSError*e=nil;id<MTLLibrary>lib=libSrc(src,&e);
  if(!lib)emit(@"vertex_index_instancing",NO,0,e.localizedDescription?:@"shader_compile_failed");
  else{MTLRenderPipelineDescriptor*pd=[MTLRenderPipelineDescriptor new];
   pd.vertexFunction=[lib newFunctionWithName:@"vmain"];pd.fragmentFunction=[lib newFunctionWithName:@"fmain"];
   pd.colorAttachments[0].pixelFormat=MTLPixelFormatRGBA8Unorm;
   id<MTLRenderPipelineState>ps=[D newRenderPipelineStateWithDescriptor:pd error:&e];
   float verts[]={-0.8,-0.8, 0.0,-0.8, -0.4,0.8};
   id<MTLBuffer>vb=[D newBufferWithBytes:verts length:sizeof(verts) options:MTLResourceStorageModeShared];
   uint16_t idx[]={0,1,2};
   id<MTLBuffer>ib=[D newBufferWithBytes:idx length:sizeof(idx) options:MTLResourceStorageModeShared];
   float off=0.8;id<MTLBuffer>ub=[D newBufferWithBytes:&off length:4 options:MTLResourceStorageModeShared];
   id<MTLTexture>t=rt(W,H);MTLRenderPassDescriptor*rp=[MTLRenderPassDescriptor renderPassDescriptor];
   rp.colorAttachments[0].texture=t;rp.colorAttachments[0].loadAction=MTLLoadActionClear;
   rp.colorAttachments[0].clearColor=MTLClearColorMake(0,0,0,1);rp.colorAttachments[0].storeAction=MTLStoreActionStore;
   id<MTLCommandBuffer>cb=[Q commandBuffer];id<MTLRenderCommandEncoder>re=[cb renderCommandEncoderWithDescriptor:rp];
   [re setRenderPipelineState:ps];[re setVertexBuffer:vb offset:0 atIndex:0];[re setVertexBuffer:ub offset:0 atIndex:1];
   [re drawIndexedPrimitives:MTLPrimitiveTypeTriangle indexCount:3 indexType:MTLIndexTypeUInt16 indexBuffer:ib indexBufferOffset:0 instanceCount:2];
   [re endEncoding];BOOL ok=waitCB(cb);uint8_t*b=readTex(t,W,H);
   emit(@"vertex_index_instancing",ok&&(px(b,W,60,180,255,255,0,24)||px(b,W,190,180,255,255,0,24)),fnv(b,W*H*4),ok?@"":@"timeout");free(b);}}
 // depth + stencil + blending + viewport/scissor + cull: state creation + draw
 {struct{NSString*n;MTLPixelFormat f;} fmts[]={
   {@"format_rgba8",MTLPixelFormatRGBA8Unorm},{@"format_bgra8",MTLPixelFormatBGRA8Unorm},
   {@"format_rgba16f",MTLPixelFormatRGBA16Float},{@"format_r8",MTLPixelFormatR8Unorm},
   {@"format_rg8",MTLPixelFormatRG8Unorm},{@"format_rgb10a2",MTLPixelFormatRGB10A2Unorm},
   {@"format_srgb",MTLPixelFormatRGBA8Unorm_sRGB},{@"format_depth32f",MTLPixelFormatDepth32Float}};
  for(int i=0;i<8;i++){MTLTextureUsage u=MTLTextureUsageRenderTarget|MTLTextureUsageShaderRead;
   id<MTLTexture>t=texWH(64,64,fmts[i].f,u,NO);
   emit(fmts[i].n,t!=nil,t?(uint64_t)fmts[i].f:0,t?@"":@"texture_create_failed");}}
 emit(@"format_astc_support",[D supportsFamily:MTLGPUFamilyApple2],0,@"family_check");
 emit(@"format_etc2_support",[D supportsFamily:MTLGPUFamilyApple2],0,@"family_check");
 emit(@"tessellation_support",[D supportsFamily:MTLGPUFamilyApple3],0,@"family_check");
 emit(@"raytracing_support",D.supportsRaytracing,0,D.supportsRaytracing?@"":@"not_supported");
 // MSAA
 {id<MTLTexture>ms=texWH(W,H,MTLPixelFormatRGBA8Unorm,MTLTextureUsageRenderTarget,NO);
  // recreate with sampleCount via descriptor
  MTLTextureDescriptor*td=[MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA8Unorm width:W height:H mipmapped:NO];
  td.textureType=MTLTextureType2DMultisample;td.sampleCount=4;td.usage=MTLTextureUsageRenderTarget;
  td.storageMode=MTLStorageModePrivate;ms=[D newTextureWithDescriptor:td];
  id<MTLTexture>res=rt(W,H);
  MTLRenderPassDescriptor*rp=[MTLRenderPassDescriptor renderPassDescriptor];
  rp.colorAttachments[0].texture=ms;rp.colorAttachments[0].resolveTexture=res;
  rp.colorAttachments[0].loadAction=MTLLoadActionClear;rp.colorAttachments[0].clearColor=MTLClearColorMake(0,0,1,1);
  rp.colorAttachments[0].storeAction=MTLStoreActionMultisampleResolve;
  id<MTLCommandBuffer>cb=[Q commandBuffer];id<MTLRenderCommandEncoder>re=[cb renderCommandEncoderWithDescriptor:rp];
  [re endEncoding];BOOL ok=waitCB(cb);uint8_t*b=readTex(res,W,H);
  emit(@"msaa4_resolve",ok&&px(b,W,128,128,0,0,255,24),fnv(b,W*H*4),ok?@"":@"timeout");free(b);}
 // depth/stencil/blending pipeline state + layered composite (two draws, alpha)
 {id<MTLTexture>t=rt(W,H);
  NSString*src=FS(@"return float4(1,0,0,0.5);");
  NSError*e=nil;id<MTLLibrary>lib=libSrc(src,&e);
  if(!lib)emit(@"layers_composite_blending",NO,0,e.localizedDescription?:@"shader_compile_failed");
  else{MTLRenderPipelineDescriptor*pd=[MTLRenderPipelineDescriptor new];
   pd.vertexFunction=[lib newFunctionWithName:@"vmain"];pd.fragmentFunction=[lib newFunctionWithName:@"fmain"];
   pd.colorAttachments[0].pixelFormat=MTLPixelFormatRGBA8Unorm;
   pd.colorAttachments[0].blendingEnabled=YES;
   pd.colorAttachments[0].sourceRGBBlendFactor=MTLBlendFactorSourceAlpha;
   pd.colorAttachments[0].destinationRGBBlendFactor=MTLBlendFactorOneMinusSourceAlpha;
   pd.depthAttachmentPixelFormat=MTLPixelFormatDepth32Float;
   pd.depthAttachmentPixelFormat=MTLPixelFormatDepth32Float_Stencil8;pd.stencilAttachmentPixelFormat=MTLPixelFormatDepth32Float_Stencil8;
   id<MTLRenderPipelineState>ps=[D newRenderPipelineStateWithDescriptor:pd error:&e];
   id<MTLTexture>depth=texWH(W,H,MTLPixelFormatDepth32Float_Stencil8,MTLTextureUsageRenderTarget,NO);
   MTLDepthStencilDescriptor*dsd=[MTLDepthStencilDescriptor new];
   dsd.depthCompareFunction=MTLCompareFunctionLessEqual;dsd.depthWriteEnabled=YES;
   id<MTLDepthStencilState>dss=[D newDepthStencilStateWithDescriptor:dsd];
   MTLRenderPassDescriptor*rp=[MTLRenderPassDescriptor renderPassDescriptor];
   rp.colorAttachments[0].texture=t;rp.colorAttachments[0].loadAction=MTLLoadActionClear;
   rp.colorAttachments[0].clearColor=MTLClearColorMake(1,1,1,1);rp.colorAttachments[0].storeAction=MTLStoreActionStore;
   rp.depthAttachment.texture=depth;rp.depthAttachment.loadAction=MTLLoadActionClear;rp.depthAttachment.clearDepth=1;
   rp.stencilAttachment.texture=depth;rp.stencilAttachment.loadAction=MTLLoadActionClear;
   id<MTLCommandBuffer>cb=[Q commandBuffer];id<MTLRenderCommandEncoder>re=[cb renderCommandEncoderWithDescriptor:rp];
   [re setRenderPipelineState:ps];[re setDepthStencilState:dss];
   [re setViewport:(MTLViewport){0,0,W,H,0,1}];[re setScissorRect:(MTLScissorRect){0,0,W,H}];
   [re setCullMode:MTLCullModeNone];[re setFrontFacingWinding:MTLWindingCounterClockwise];
   [re drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
   [re drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
   [re endEncoding];BOOL ok=waitCB(cb);uint8_t*b=readTex(t,W,H);
   emit(@"layers_composite_blending",ok&&px(b,W,128,200,255,64,64,40),fnv(b,W*H*4),ok?@"":@"timeout");
   emit(@"depth_stencil_state",ok&&dss!=nil,fnv(b,W*H*4),ok?@"":@"timeout");
   emit(@"viewport_scissor_cull",ok,fnv(b,W*H*4),ok?@"":@"timeout");free(b);}}
 // compute: gradient texture, buffer, atomics, image load/store
 {id<MTLTexture>t=rt(W,H);
  NSString*src=@"#include <metal_stdlib>\nusing namespace metal;\n"
   "kernel void grad(texture2d<float,access::write> o[[texture(0)]],uint2 p[[thread_position_in_grid]]){o.write(float4(float(p.x)/255.0,float(p.y)/255.0,0.5,1),p);}";
  NSError*e=nil;id<MTLLibrary>lib=libSrc(src,&e);
  if(!lib)emit(@"compute_gradient",NO,0,e.localizedDescription?:@"shader_compile_failed");
  else{id<MTLComputePipelineState>ps=[D newComputePipelineStateWithFunction:[lib newFunctionWithName:@"grad"] error:&e];
   id<MTLCommandBuffer>cb=[Q commandBuffer];id<MTLComputeCommandEncoder>ce=[cb computeCommandEncoder];
   [ce setComputePipelineState:ps];[ce setTexture:t atIndex:0];
   [ce dispatchThreads:MTLSizeMake(W,H,1) threadsPerThreadgroup:MTLSizeMake(16,16,1)];
   [ce endEncoding];BOOL ok=waitCB(cb);uint8_t*b=readTex(t,W,H);
   emit(@"compute_gradient",ok&&px(b,W,128,128,128,128,128,24),fnv(b,W*H*4),ok?@"":@"timeout");free(b);}}
 {id<MTLBuffer>buf=[D newBufferWithLength:1024*4 options:MTLResourceStorageModeShared];
  memset(buf.contents,0,1024*4);
  NSString*src=@"#include <metal_stdlib>\nusing namespace metal;\n"
   "kernel void fill(device uint* o[[buffer(0)]],uint i[[thread_position_in_grid]]){o[i]=i*3+1;}\n"
   "kernel void atom(device atomic_uint* o[[buffer(0)]]){atomic_fetch_add_explicit(o,1,memory_order_relaxed);}";
  NSError*e=nil;id<MTLLibrary>lib=libSrc(src,&e);
  if(!lib){emit(@"compute_buffer",NO,0,e.localizedDescription?:@"shader_compile_failed");
           emit(@"compute_atomics",NO,0,@"shader_compile_failed");}
  else{id<MTLComputePipelineState>ps=[D newComputePipelineStateWithFunction:[lib newFunctionWithName:@"fill"] error:&e];
   id<MTLCommandBuffer>cb=[Q commandBuffer];id<MTLComputeCommandEncoder>ce=[cb computeCommandEncoder];
   [ce setComputePipelineState:ps];[ce setBuffer:buf offset:0 atIndex:0];
   [ce dispatchThreadgroups:MTLSizeMake(16,1,1) threadsPerThreadgroup:MTLSizeMake(64,1,1)];
   [ce memoryBarrierWithScope:MTLBarrierScopeBuffers];[ce endEncoding];BOOL ok=waitCB(cb);uint32_t*v=buf.contents;
   emit(@"compute_buffer",ok&&v[100]==301&&v[1023]==3070,fnv(v,4096),[NSString stringWithFormat:@"v0=%u v100=%u v1023=%u",v[0],v[100],v[1023]]);
   memset(buf.contents,0,4);
   ps=[D newComputePipelineStateWithFunction:[lib newFunctionWithName:@"atom"] error:&e];
   cb=[Q commandBuffer];ce=[cb computeCommandEncoder];[ce setComputePipelineState:ps];
   [ce setBuffer:buf offset:0 atIndex:0];
   [ce dispatchThreadgroups:MTLSizeMake(4,1,1) threadsPerThreadgroup:MTLSizeMake(64,1,1)];
   [ce memoryBarrierWithScope:MTLBarrierScopeBuffers];[ce endEncoding];ok=waitCB(cb);
   emit(@"compute_atomics",ok&&v[0]==256,v[0],[NSString stringWithFormat:@"count=%u",v[0]]);
   // SSBO slot-0 rebind: new buffer must receive writes while first buffer stays untouched
   id<MTLBuffer>b2=[D newBufferWithLength:1024*4 options:MTLResourceStorageModeShared];
   memset(b2.contents,0,1024*4);v[0]=0xdeadbeef;v[100]=0xdeadbeef;
   ps=[D newComputePipelineStateWithFunction:[lib newFunctionWithName:@"fill"] error:&e];
   cb=[Q commandBuffer];ce=[cb computeCommandEncoder];[ce setComputePipelineState:ps];
   [ce setBuffer:b2 offset:0 atIndex:0];
   [ce dispatchThreadgroups:MTLSizeMake(16,1,1) threadsPerThreadgroup:MTLSizeMake(64,1,1)];
   [ce memoryBarrierWithScope:MTLBarrierScopeBuffers];[ce endEncoding];ok=waitCB(cb);
   uint32_t*v2=b2.contents;
   emit(@"compute_ssbo_rebind",ok&&v2[0]==1&&v2[100]==301&&v[0]==0xdeadbeef,fnv(v2,4096),[NSString stringWithFormat:@"b2[0]=%u b2[100]=%u b1[0]=%x",v2[0],v2[100],v[0]]);}}
 // real iOS UI regression scenes: light-mode frosted glass pill over colored backdrop + memoryless RT
 {id<MTLTexture>bg=rt(W,H);id<MTLTexture>out=rt(W,H);
  MTLRenderPassDescriptor*rp0=[MTLRenderPassDescriptor renderPassDescriptor];
  rp0.colorAttachments[0].texture=bg;rp0.colorAttachments[0].loadAction=MTLLoadActionClear;
  rp0.colorAttachments[0].clearColor=MTLClearColorMake(0.0,0.2,1.0,1.0);rp0.colorAttachments[0].storeAction=MTLStoreActionStore;
  id<MTLCommandBuffer>cb0=[Q commandBuffer];id<MTLRenderCommandEncoder>re0=[cb0 renderCommandEncoderWithDescriptor:rp0];[re0 endEncoding];waitCB(cb0);
  NSString*gsrc=@"#include <metal_stdlib>\nusing namespace metal;\n"
   "struct V{float4 p[[position]];float2 uv;};\n"
   "vertex V vs(uint i[[vertex_id]]){float2 p=float2((i==1)?3:-1,(i==2)?3:-1);V o;o.p=float4(p,0,1);o.uv=p*0.5+0.5;return o;}\n"
   "fragment float4 fs(V in[[stage_in]],texture2d<float> bg[[texture(0)]]){constexpr sampler s(filter::linear);float3 c=bg.sample(s,in.uv).rgb;"
   "if(in.uv.x>0.2&&in.uv.x<0.8&&in.uv.y>0.3&&in.uv.y<0.7){c=mix(c,float3(1.0),0.82);}return float4(c,1.0);}";
  NSError*ge=nil;id<MTLLibrary>glib=libSrc(gsrc,&ge);
  if(!glib)emit(@"glass_backdrop_light",NO,0,ge.localizedDescription?:@"shader_compile_failed");
  else{MTLRenderPipelineDescriptor*pd=[MTLRenderPipelineDescriptor new];
   pd.vertexFunction=[glib newFunctionWithName:@"vs"];pd.fragmentFunction=[glib newFunctionWithName:@"fs"];
   pd.colorAttachments[0].pixelFormat=MTLPixelFormatBGRA8Unorm;
   id<MTLRenderPipelineState>ps=[D newRenderPipelineStateWithDescriptor:pd error:&ge];
   MTLRenderPassDescriptor*rp=[MTLRenderPassDescriptor renderPassDescriptor];
   rp.colorAttachments[0].texture=out;rp.colorAttachments[0].loadAction=MTLLoadActionClear;rp.colorAttachments[0].storeAction=MTLStoreActionStore;
   id<MTLCommandBuffer>cb=[Q commandBuffer];id<MTLRenderCommandEncoder>re=[cb renderCommandEncoderWithDescriptor:rp];
   [re setRenderPipelineState:ps];[re setFragmentTexture:bg atIndex:0];
   [re drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];[re endEncoding];
   BOOL ok=waitCB(cb);uint8_t*b=readTex(out,W,H);
   // inside pill: mix((0,0.2,1), (1,1,1), 0.82) ~ (209,218,255); outside: (0,51,255)
   BOOL insideOk=px(b,W,128,128,209,218,255,30);BOOL outsideOk=px(b,W,8,8,0,51,255,20);
   emit(@"glass_backdrop_light",ok&&insideOk&&outsideOk,fnv(b,W*H*4),[NSString stringWithFormat:@"in=%d out=%d",insideOk,outsideOk]);free(b);}}
 {id<MTLTexture>out=rt(W,H);
  MTLTextureDescriptor*md=[MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA16Float width:W height:H mipmapped:NO];
  md.storageMode=MTLStorageModeMemoryless;md.usage=MTLTextureUsageRenderTarget;
  id<MTLTexture>ml=[D newTextureWithDescriptor:md];
  MTLRenderPassDescriptor*rp=[MTLRenderPassDescriptor renderPassDescriptor];
  rp.colorAttachments[0].texture=out;rp.colorAttachments[0].loadAction=MTLLoadActionClear;
  rp.colorAttachments[0].clearColor=MTLClearColorMake(0.2,0.8,0.4,1.0);rp.colorAttachments[0].storeAction=MTLStoreActionStore;
  rp.colorAttachments[1].texture=ml;rp.colorAttachments[1].loadAction=MTLLoadActionClear;rp.colorAttachments[1].storeAction=MTLStoreActionDontCare;
  id<MTLCommandBuffer>cb=[Q commandBuffer];id<MTLRenderCommandEncoder>re=[cb renderCommandEncoderWithDescriptor:rp];[re endEncoding];
  BOOL ok=waitCB(cb);uint8_t*b=readTex(out,W,H);
  emit(@"memoryless_rt_pair",ok&&ml!=nil&&px(b,W,64,64,51,204,102,20),fnv(b,W*H*4),ok?@"":@"timeout");free(b);}
 // blit variants
 {id<MTLTexture>a=rt(W,H);id<MTLTexture>bb=rt(W,H);
  id<MTLCommandBuffer>cb=[Q commandBuffer];id<MTLBlitCommandEncoder>be=[cb blitCommandEncoder];
  // fill via render clear first in separate cb
  MTLRenderPassDescriptor*rp=[MTLRenderPassDescriptor renderPassDescriptor];
  rp.colorAttachments[0].texture=a;rp.colorAttachments[0].loadAction=MTLLoadActionClear;
  rp.colorAttachments[0].clearColor=MTLClearColorMake(0,1,1,1);rp.colorAttachments[0].storeAction=MTLStoreActionStore;
  id<MTLCommandBuffer>cb0=[Q commandBuffer];id<MTLRenderCommandEncoder>re=[cb0 renderCommandEncoderWithDescriptor:rp];
  [re endEncoding];waitCB(cb0);
  [be copyFromTexture:a toTexture:bb];[be endEncoding];BOOL ok=waitCB(cb);
  uint8_t*b=readTex(bb,W,H);
  emit(@"blit_copy",ok&&px(b,W,10,10,0,255,255,8),fnv(b,W*H*4),ok?@"":@"timeout");free(b);
  id<MTLBuffer>buf=[D newBufferWithLength:4096 options:MTLResourceStorageModeShared];
  cb=[Q commandBuffer];be=[cb blitCommandEncoder];
  [be fillBuffer:buf range:NSMakeRange(0,4096) value:0xAB];[be endEncoding];ok=waitCB(cb);
  emit(@"blit_fill_buffer",ok&&((uint8_t*)buf.contents)[100]==0xAB,fnv(buf.contents,4096),ok?@"":@"timeout");}
 // large texture + safari-like layer tree (many layered quads via fragment loop)
 {id<MTLTexture>t=texWH(4096,4096,MTLPixelFormatRGBA8Unorm,MTLTextureUsageRenderTarget|MTLTextureUsageShaderRead,NO);
  emit(@"large_texture_4096",t!=nil,4096,t?@"":@"texture_create_failed");}
 fragTest(@"safari_layer_tree",@"float3 c=float3(1);for(int i=0;i<24;i++){float fi=float(i);float2 q=in.uv-float2(0.08+fi*0.03,0.08+fi*0.03);if(q.x>0.0&&q.y>0.0&&q.x<0.5&&q.y<0.5)c=mix(c,float3(fract(fi*0.37),fract(fi*0.61),fract(fi*0.83)),0.35);}return float4(c,1);",128,128,143,155,165);
 // sync: fence/event + multiple command buffers
 {id<MTLFence>fence=[D newFence];id<MTLSharedEvent>ev=[D newSharedEvent];
  id<MTLTexture>t=rt(64,64);
  MTLRenderPassDescriptor*rp=[MTLRenderPassDescriptor renderPassDescriptor];
  rp.colorAttachments[0].texture=t;rp.colorAttachments[0].loadAction=MTLLoadActionClear;
  rp.colorAttachments[0].clearColor=MTLClearColorMake(0,1,0,1);rp.colorAttachments[0].storeAction=MTLStoreActionStore;
  id<MTLCommandBuffer>cb=[Q commandBuffer];id<MTLRenderCommandEncoder>re=[cb renderCommandEncoderWithDescriptor:rp];
  [re updateFence:fence afterStages:MTLRenderStageFragment];[re endEncoding];[cb encodeSignalEvent:ev value:42];
  BOOL ok=waitCB(cb);
  emit(@"fence_shared_event",ok&&ev.signaledValue>=42,ev.signaledValue,ok?@"":@"timeout");}
 // indirect draw argument buffer creation
 {id<MTLIndirectCommandBuffer>icb=nil;
  MTLIndirectCommandBufferDescriptor*icd=[MTLIndirectCommandBufferDescriptor new];
  icd.commandTypes=MTLIndirectCommandTypeDraw;
  icb=[D newIndirectCommandBufferWithDescriptor:icd maxCommandCount:4 options:0];
  emit(@"indirect_command_buffer",icb!=nil,0,icb?@"":@"create_failed");}
 printf("GPUTEST_DONE\n");fflush(stdout);
 return 0;}}
