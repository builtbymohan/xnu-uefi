#import <Metal/Metal.h>
#import <Foundation/Foundation.h>
#include <stdint.h>
#include <string.h>
static id<MTLDevice>D; static id<MTLCommandQueue>Q;
static BOOL waitCB(id<MTLCommandBuffer>cb){dispatch_semaphore_t s=dispatch_semaphore_create(0);[cb addCompletedHandler:^(id<MTLCommandBuffer>b){dispatch_semaphore_signal(s);}];[cb commit];return dispatch_semaphore_wait(s,dispatch_time(DISPATCH_TIME_NOW,8*NSEC_PER_SEC))==0;}
static id<MTLComputePipelineState>mkpipe(NSString*src,NSString*fn){NSError*e=nil;id<MTLLibrary>l=[D newLibraryWithSource:src options:nil error:&e];if(!l){printf("libfail %s\n",e.localizedDescription.UTF8String);return nil;}return [D newComputePipelineStateWithFunction:[l newFunctionWithName:fn] error:&e];}
static void run(const char*name,id<MTLComputePipelineState>ps,id<MTLBuffer>buf,int idx,int off,int groups,int tpg,int mode){
 id<MTLCommandBuffer>cb=[Q commandBuffer];id<MTLComputeCommandEncoder>ce=[cb computeCommandEncoder];
 [ce setComputePipelineState:ps];[ce setBuffer:buf offset:off atIndex:idx];
 if(mode==0)[ce dispatchThreadgroups:MTLSizeMake(groups,1,1) threadsPerThreadgroup:MTLSizeMake(tpg,1,1)];
 else [ce dispatchThreads:MTLSizeMake(groups*tpg,1,1) threadsPerThreadgroup:MTLSizeMake(tpg,1,1)];
 [ce memoryBarrierWithScope:MTLBarrierScopeBuffers];[ce endEncoding];BOOL ok=waitCB(cb);
 uint32_t*v=(uint32_t*)((uint8_t*)buf.contents+off);
 printf("SSBOPROBE %s ok=%d err=%s v0=%u v1=%u v100=%u v1023=%u\n",name,ok,cb.error?cb.error.localizedDescription.UTF8String:"-",v[0],v[1],v[100],v[1023]);fflush(stdout);}
int main(){@autoreleasepool{D=MTLCreateSystemDefaultDevice();if(!D){printf("SSBOPROBE no_device\n");return 1;}Q=[D newCommandQueue];
 NSString*src=@"#include <metal_stdlib>\nusing namespace metal;\n"
  "kernel void fill0(device uint* o[[buffer(0)]],uint i[[thread_position_in_grid]]){o[i]=i*3+1;}\n"
  "kernel void fill1(device uint* o[[buffer(1)]],uint i[[thread_position_in_grid]]){o[i]=i*3+1;}\n"
  "kernel void fillc(constant uint& c[[buffer(1)]],device uint* o[[buffer(0)]],uint i[[thread_position_in_grid]]){o[i]=c+i;}\n"
  "kernel void atom(device atomic_uint* o[[buffer(0)]]){atomic_fetch_add_explicit(o,1,memory_order_relaxed);}";
 id<MTLComputePipelineState>p0=mkpipe(src,@"fill0"),p1=mkpipe(src,@"fill1"),pa=mkpipe(src,@"atom");
 // 1 first dispatch fresh process, sentinel
 id<MTLBuffer>b=[D newBufferWithLength:4096 options:MTLResourceStorageModeShared];uint32_t*v=b.contents;for(int i=0;i<1024;i++)v[i]=0xdead0000+i;
 run("first_sentinel",p0,b,0,0,16,64,0);
 // 2 same buffer again sentinel
 for(int i=0;i<1024;i++)v[i]=0xbeef0000+i; run("same_buffer_again",p0,b,0,0,16,64,0);
 // 3 new buffer
 id<MTLBuffer>b2=[D newBufferWithLength:4096 options:MTLResourceStorageModeShared];memset(b2.contents,0,4096);
 for(int i=0;i<1024;i++)v[i]=0xcafe0000+i;
 run("new_buffer",p0,b2,0,0,16,64,0);
 printf("SSBOPROBE check_first_again v0=0x%x v100=0x%x\n",v[0],v[100]);
 // 4 dispatchThreads
 memset(b2.contents,0,4096); run("dispatch_threads",p0,b2,0,0,16,64,1);
 // 5 buffer index 1
 memset(b2.contents,0,4096); run("buffer_index1",p1,b2,1,0,16,64,0);
 // 6 offset 256
 id<MTLBuffer>b3=[D newBufferWithLength:8192 options:MTLResourceStorageModeShared];memset(b3.contents,0,8192);
 run("offset256",p0,b3,0,256,16,64,0);
 // 7 small: 1 group 64
 memset(b2.contents,0,4096); run("small_1x64",p0,b2,0,0,1,64,0);
 // 8 atomics fresh buffer
 id<MTLBuffer>b4=[D newBufferWithLength:4096 options:MTLResourceStorageModeShared];memset(b4.contents,0,4096);
 run("atomics_new",pa,b4,0,0,4,64,0);
 // 9 private storage + blit readback
 id<MTLBuffer>bp=[D newBufferWithLength:4096 options:MTLResourceStorageModePrivate];
 id<MTLBuffer>br=[D newBufferWithLength:4096 options:MTLResourceStorageModeShared];memset(br.contents,0,4096);
 {id<MTLCommandBuffer>cb=[Q commandBuffer];id<MTLComputeCommandEncoder>ce=[cb computeCommandEncoder];
  [ce setComputePipelineState:p0];[ce setBuffer:bp offset:0 atIndex:0];
  [ce dispatchThreadgroups:MTLSizeMake(16,1,1) threadsPerThreadgroup:MTLSizeMake(64,1,1)];[ce endEncoding];
  id<MTLBlitCommandEncoder>be=[cb blitCommandEncoder];[be copyFromBuffer:bp sourceOffset:0 toBuffer:br destinationOffset:0 size:4096];[be endEncoding];
  BOOL ok=waitCB(cb);uint32_t*r=br.contents;printf("SSBOPROBE private_blit ok=%d v0=%u v100=%u v1023=%u\n",ok,r[0],r[100],r[1023]);}
}return 0;}
