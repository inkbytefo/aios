U0 ThCaptureStart()
{
  th_stdout_size=0;
  th_stdout_short=FALSE;
  th_capture=Fs;
}

U8 ThEvaluate(U8 *p)
{
  U8 status=TH_OK;
  try {
    ExePutS2(p);
  } catch {
    PutExcept;
    Fs->catch_except=TRUE;
    status=TH_FAILURE;
  }
  return status;
}

U0 ThCaptureReply(U8 status)
{
  th_capture=NULL;
  if (status==TH_OK && th_stdout_short)
    status=TH_STDOUT_TRUNCATED;
  ThReply(status,th_stdout,th_stdout_size);
}

U0 ThExecute(U8 *p)
{
  ThCaptureStart;
  ThCaptureReply(ThEvaluate(p));
}
