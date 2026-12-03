#define TH_RUNTIME_EXCEPT 6

I64 th_last_exception=0;

U8 ThEvaluate(U8 *p)
{
  U8 status=TH_OK;
  I64 i,delta;
  CHash *sym;
  U8 *name;
  try {
    ExePutS2(p);
  } catch {
    Fs->catch_except=TRUE;
    status=TH_RUNTIME_EXCEPT;
    th_last_exception=Fs->except_ch;
    th_stdout_size=0;
    th_stdout_short=FALSE;
    "code=0x%016X\n",Fs->except_ch;
    for (i=0;i<TASK_EXCEPT_CALLERS && Fs->except_callers[i];i++) {
      sym=FunSegFind(Fs->except_callers[i],&delta);
      name="";
      if (sym)
        name=sym->str;
      "frame.%d=0x%016X,%s\n",i,Fs->except_callers[i],name;
    }
  }
  return status;
}
