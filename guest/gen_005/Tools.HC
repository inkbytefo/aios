#define TH_TOOL_COUNT 12
#define TH_TOOL_NAME 24

class CThTool
{
  U8 name[TH_TOOL_NAME];
  I64 (*call)();
};

CThTool th_tools[TH_TOOL_COUNT];
I64 th_tool_count=0;

I64 ThFindTool(U8 *name)
{
  I64 i;
  for (i=0;i<th_tool_count;i++)
    if (!StrCmp(name,th_tools[i].name))
      return i;
  return -1;
}

Bool ThRegisterTool(U8 *name,I64 (*call)())
{
  I64 n,i;
  if (!name || !call || th_tool_count>=TH_TOOL_COUNT)
    return FALSE;
  n=StrLen(name);
  if (!n || n>=TH_TOOL_NAME || ThFindTool(name)>=0)
    return FALSE;
  for (i=0;i<n;i++)
    if (!(('A'<=name[i]<='Z') || ('0'<=name[i]<='9') || name[i]=='.'))
      return FALSE;
  StrCpy(th_tools[th_tool_count].name,name);
  th_tools[th_tool_count].call=call;
  th_tool_count++;
  return TRUE;
}

I64 ThToolFree()
{
  return MaxI64(ThLargestRun(sys_code_bp),ThLargestRun(sys_data_bp));
}

U0 ThToolsInit()
{
  ThRegisterTool("SYS.MEM",&ThToolFree);
  ThRegisterTool("SYS.TASKS",&ThTaskCount);
  ThRegisterTool("SYS.CACHE",&ThKernelCacheBudget);
}

U0 ThCallTool(U8 *name,I64 n)
{
  I64 slot,result;
  if (!n || StrLen(name)!=n) {
    ThReply(TH_BAD_REQUEST);
    return;
  }
  slot=ThFindTool(name);
  if (slot<0) {
    ThReply(TH_FAILURE);
    return;
  }
  result=(*th_tools[slot].call)();
  ThReply(TH_OK,&result,sizeof(result));
}

U0 ThListTools()
{
  U8 buf[TH_TOOL_COUNT*TH_TOOL_NAME];
  I64 i,pos=0,n;
  for (i=0;i<th_tool_count;i++) {
    n=StrLen(th_tools[i].name);
    MemCpy(buf+pos,th_tools[i].name,n);
    pos+=n;
    buf[pos++]='\n';
  }
  ThReply(TH_OK,buf,pos);
}
