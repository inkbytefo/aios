// A batch consists of a U16 count and repeated U16 byte length / source pairs.
I64 ThValidateBatch(U8 *p,I64 n)
{
  I64 count,i,len,at=2;
  if (n<2)
    return -1;
  count=*p(U16 *);
  if (count>128)
    return -1;
  for (i=0;i<count;i++) {
    if (at+2>n)
      return -1;
    len=*(p+at)(U16 *);
    at+=2;
    if (!len || len>4096 || at+len>n)
      return -1;
    at+=len;
  }
  if (at!=n)
    return -1;
  return count;
}

U0 ThBatch(U8 *p,I64 n)
{
  U8 block[4097],status=TH_OK;
  I64 count=ThValidateBatch(p,n),i,len,at=2;
  if (count<0) {
    ThReply(TH_BAD_REQUEST);
    return;
  }
  ThCaptureStart;
  for (i=0;i<count && status==TH_OK;i++) {
    len=*(p+at)(U16 *);
    at+=2;
    MemCpy(block,p+at,len);
    block[len]=0;
    if (StrLen(block)!=len)
      status=TH_BAD_REQUEST;
    else
      status=ThEvaluate(block);
    at+=len;
  }
  ThCaptureReply(status);
}
