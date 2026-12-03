// Fixed backing allocation. Reset invalidates all prior arena pointers.
#define TH_ARENA_MIB 16
U8 *th_arena;
I64 th_arena_used=0,th_arena_capacity=TH_ARENA_MIB*1024*1024;

U8 *ThArenaAlloc(I64 bytes)
{
  U8 *address=NULL;
  if (bytes<=0 || bytes>th_arena_capacity)
    return NULL;
  bytes=(bytes+15)&~15;
  PUSHFD
  CLI
  if (bytes<=th_arena_capacity-th_arena_used) {
    address=th_arena+th_arena_used;
    th_arena_used+=bytes;
  }
  POPFD
  return address;
}

U0 ThArenaInfo(Bool reset=FALSE)
{
  I64 stats[3];
  F64 before=tS;
  if (reset)
    th_arena_used=0;
  stats[2]=(tS-before)*1000000;
  stats[0]=th_arena_capacity;
  stats[1]=th_arena_used;
  ThReply(TH_OK,stats,sizeof(stats));
}
