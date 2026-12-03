// TempleHarness COM1 daemon for TempleOS 5.03. Wire integers are little-endian.
#define TH_UART 0x3F8
#define TH_LIMIT 131072
#define TH_CHUNK 16
#define TH_STDOUT_LIMIT 16384
#define TH_ACK 6
#define TH_OK 0
#define TH_BAD_CRC 1
#define TH_BAD_REQUEST 2
#define TH_FAILURE 3
#define TH_STDOUT_TRUNCATED 4

U8 *th_input, *th_stdout;
I64 th_stdout_size;
Bool th_stdout_short;
CTask *th_capture;

U0 ThUartInit()
{
  OutU8(TH_UART+1,0);
  OutU8(TH_UART+3,0x80);
  OutU8(TH_UART,1);
  OutU8(TH_UART+1,0);
  OutU8(TH_UART+3,3);
  OutU8(TH_UART+2,7);
  OutU8(TH_UART+4,3);
}

U8 ThRx()
{
  while (!(InU8(TH_UART+5)&1))
    Yield;
  return InU8(TH_UART);
}

U0 ThTx(U8 ch)
{
  while (!(InU8(TH_UART+5)&0x20))
    Yield;
  OutU8(TH_UART,ch);
}

U0 ThSend(U8 *p,I64 n)
{
  I64 i;
  for (i=0;i<n;i++)
    ThTx(p[i]);
}

U32 ThCrcUpdate(U32 crc,U8 *p,I64 n)
{
  I64 i,j;
  for (i=0;i<n;i++) {
    crc^=p[i];
    for (j=0;j<8;j++)
      crc=(crc>>1)^(0xEDB88320&-(crc&1));
  }
  return crc;
}

U0 ThReply(U8 status,U8 *p=NULL,I64 n=0)
{
  U8 header[11];
  U32 crc;
  header[0]='T';
  header[1]='R';
  header[2]=status;
  *(header+3)(U32 *)=n;
  crc=ThCrcUpdate(0xFFFFFFFF,header+2,5);
  *(header+7)(U32 *)=~ThCrcUpdate(crc,p,n);
  ThSend(header,11);
  ThSend(p,n);
}

U0 ThStdoutByte(U8 ch)
{
  if (th_stdout_size<TH_STDOUT_LIMIT)
    th_stdout[th_stdout_size++]=ch;
  else
    th_stdout_short=TRUE;
}

Bool ThPutKey(I64 ch,I64)
{
  if (th_capture==Fs && ch)
    ThStdoutByte(ch);
  return FALSE;
}

Bool ThPutS(U8 *p)
{
  if (th_capture==Fs)
    while (*p)
      ThStdoutByte(*p++);
  return FALSE;
}

I64 ThLargestRun(CBlkPool *bp)
{
  CMemBlk *m;
  I64 i,pages=0;
  if (!bp)
    return 0;
  PUSHFD
  CLI
  while (LBts(&bp->locked_flags,BPlf_LOCKED))
    PAUSE
  for (m=bp->mem_free_lst;m;m=m->next)
    pages=MaxI64(pages,m->pags);
  for (i=1;i<MEM_FREE_PAG_HASH_SIZE;i++)
    if (bp->free_pag_hash[i])
      pages=MaxI64(pages,bp->free_pag_hash[i]->pags);
  for (i=0;i<64-MEM_PAG_BITS;i++)
    if (bp->free_pag_hash2[i])
      pages=MaxI64(pages,bp->free_pag_hash2[i]->pags);
  LBtr(&bp->locked_flags,BPlf_LOCKED);
  POPFD
  return pages<<MEM_PAG_BITS;
}

I64 ThTaskCount()
{
  CTask *task=Fs;
  I64 count=0;
  PUSHFD
  CLI
  do {
    count++;
    task=task->next_task;
  } while (task!=Fs);
  POPFD
  return count;
}

U0 ThExecute(U8 *p)
{
  U8 status=TH_OK;
  th_stdout_size=0;
  th_stdout_short=FALSE;
  th_capture=Fs;
  try {
    ExePutS2(p);
  } catch {
    PutExcept;
    Fs->catch_except=TRUE;
    status=TH_FAILURE;
  }
  th_capture=NULL;
  if (status==TH_OK && th_stdout_short)
    status=TH_STDOUT_TRUNCATED;
  ThReply(status,th_stdout,th_stdout_size);
}

U0 ThDispatch(U8 cmd,U8 *p,I64 n)
{
  U8 *data, *end;
  I64 size, stats[2];
  switch (cmd) {
    case 1:
      if (n)
        ThReply(TH_BAD_REQUEST);
      else
        ThReply(TH_OK,"PONG",4);
      break;
    case 2:
      if (StrLen(p)!=n)
        ThReply(TH_BAD_REQUEST);
      else
        ThExecute(p);
      break;
    case 3:
      if (!n || StrLen(p)!=n) {
        ThReply(TH_BAD_REQUEST);
        break;
      }
      data=FileRead(p,&size);
      if (!data || size>TH_LIMIT)
        ThReply(TH_FAILURE);
      else
        ThReply(TH_OK,data,size);
      Free(data);
      break;
    case 4:
      end=p+StrLen(p);
      if (end>=p+n || end==p) {
        ThReply(TH_BAD_REQUEST);
        break;
      }
      size=n-(end-p)-1;
      if (!FileWrite(p,end+1,size))
        ThReply(TH_FAILURE);
      else
        ThReply(TH_OK);
      break;
    case 5:
      if (n) {
        ThReply(TH_BAD_REQUEST);
        break;
      }
      stats[0]=MaxI64(ThLargestRun(sys_code_bp),ThLargestRun(sys_data_bp));
      stats[1]=ThTaskCount;
      ThReply(TH_OK,stats,sizeof(stats));
      break;
    default:
      ThReply(TH_BAD_REQUEST);
  }
}

U0 ThRun()
{
  U8 header[9],ch;
  I64 i,j,n;
  U32 crc;
  th_input=MAlloc(TH_LIMIT+512);
  th_stdout=MAlloc(TH_STDOUT_LIMIT);
  KeyDevAdd(&ThPutKey,&ThPutS,0x20000000);
  ThUartInit;
  ThSend("TH READY 1\n",11);
  while (TRUE) {
next_frame:
    while (ThRx!='T');
    do
      ch=ThRx;
    while (ch=='T');
    if (ch!='H')
      goto next_frame;
    for (i=0;i<9;i++)
      header[i]=ThRx;
    n=*(header+1)(U32 *);
    if (n>TH_LIMIT) {
      ThTx(21);
      goto next_frame;
    }
    ThTx(TH_ACK);
    for (i=0;i<n;) {
      for (j=0;j<TH_CHUNK && i<n;j++,i++)
        th_input[i]=ThRx;
      ThTx(TH_ACK);
    }
    MemSet(th_input+n,0,512);
    crc=ThCrcUpdate(0xFFFFFFFF,header,5);
    crc=~ThCrcUpdate(crc,th_input,n);
    if (crc!=*(header+5)(U32 *))
      ThReply(TH_BAD_CRC);
    else
      try
        ThDispatch(header[0],th_input,n);
      catch {
        Fs->catch_except=TRUE;
        ThReply(TH_FAILURE);
      }
  }
}

U0 ThStart()
{
  Spawn(&ThRun,NULL,"TempleHarness");
}
