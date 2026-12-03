// TOOL_INVOKE (15): NUL-terminated tool name, then tool-defined argument bytes.
U8 *th_tool_arg=NULL;
I64 th_tool_arg_size=0;

U0 ThInvokeTool(U8 *p,I64 n)
{
  I64 size=StrLen(p),slot,result=0,i;
  U8 status=TH_OK;
  if (!size || size>=n) {
    ThReply(TH_BAD_REQUEST);
    return;
  }
  slot=ThFindTool(p);
  if (slot<0) {
    ThReply(TH_FAILURE);
    return;
  }
  th_tool_arg=p+size+1;
  th_tool_arg_size=n-size-1;
  ThCaptureStart;
  try {
    result=(*th_tools[slot].call)();
  } catch {
    Fs->catch_except=TRUE;
    status=TH_RUNTIME_EXCEPT;
    th_stdout_size=0;
    "code=0x%016X\n",Fs->except_ch;
  }
  th_tool_arg=NULL;
  th_tool_arg_size=0;
  if (status!=TH_OK) {
    ThCaptureReply(status);
    return;
  }
  th_capture=NULL;
  if (th_stdout_short || th_stdout_size>TH_STDOUT_LIMIT-8) {
    ThReply(TH_STDOUT_TRUNCATED);
    return;
  }
  for (i=th_stdout_size;i>0;i--)
    th_stdout[i+7]=th_stdout[i-1];
  *th_stdout(I64 *)=result;
  ThReply(TH_OK,th_stdout,th_stdout_size+8);
}
