// Each .HC file is an independent directory entry and source record.
#define TH_TOOLS_DIR "C:/Home/Tools"
#define TH_TOOL_SOURCE_LIMIT 8192
#define TH_TOOL_COMPILE_ERROR 7

Bool ThToolId(U8 *name)
{
  I64 i,n=StrLen(name);
  if (!n || n>=TH_TOOL_NAME)
    return FALSE;
  for (i=0;i<n;i++)
    if (!(('A'<=name[i]<='Z') || ('0'<=name[i]<='9') || name[i]=='_'))
      return FALSE;
  return TRUE;
}

CHashTable *ThCompileTool(U8 *source,U8 **entry)
{
  CHashTable *saved=Fs->hash_table,*scope=HashTableNew(64);
  CCmpCtrl *mark=Fs->last_cc,*cc;
  CHashFun *fn=NULL;
  I64 okay=FALSE;
  scope->next=saved;
  Fs->hash_table=scope;
  ThCaptureStart;
  try {
    okay=ExePutS2(source,NULL,CCF_JUST_LOAD);
  } catch {
    Fs->catch_except=TRUE;
    while (Fs->last_cc!=mark) {
      cc=Fs->last_cc;
      QueRem(cc);
      CmpCtrlDel(cc);
    }
  }
  th_capture=NULL;
  Fs->hash_table=saved;
  if (okay)
    fn=HashSingleTableFind("ToolMain",scope,HTT_FUN);
  if (fn && fn->exe_addr && !Bt(&fn->flags,Cf_EXTERN) && !fn->arg_cnt &&
      fn->return_class->raw_type==RT_I64) {
    *entry=fn->exe_addr;
    return scope;
  }
  HashTableDel(scope);
  return NULL;
}

U0 ThLoadTool(CDirEntry *item)
{
  U8 id[TH_TOOL_NAME],*source;
  I64 i,n=StrLen(item->name)-3,size,slot;
  U8 *entry;
  CHashTable *scope;
  if (n<=0 || n>=TH_TOOL_NAME)
    return;
  for (i=0;i<n;i++)
    id[i]=ToUpper(item->name[i]);
  id[n]=0;
  if (!ThToolId(id) || ThFindTool(id)>=0)
    return;
  source=FileRead(item->full_name,&size);
  if (!source)
    return;
  if (size>0 && size<=TH_TOOL_SOURCE_LIMIT && StrLen(source)==size &&
      (scope=ThCompileTool(source,&entry))) {
    slot=th_tool_count++;
    StrCpy(th_tools[slot].name,id);
    th_tools[slot].call=entry;
    th_tools[slot].scope=scope;
  }
  Free(source);
}

U0 ThLoadTools()
{
  CDirEntry *files,*item;
  if (!FileFind(TH_TOOLS_DIR))
    DirMk(TH_TOOLS_DIR);
  files=FilesFind("C:/Home/Tools/*.HC",FUF_JUST_FILES);
  for (item=files;item && th_tool_count<TH_TOOL_COUNT;item=item->next)
    ThLoadTool(item);
  DirTreeDel(files);
}

U0 ThPersistTool(U8 *name,I64 n)
{
  I64 length=StrLen(name),size=n-length-1,slot;
  U8 *source=name+length+1,path[64];
  U8 *entry;
  CHashTable *scope;
  if (!ThToolId(name) || size<=0 || size>TH_TOOL_SOURCE_LIMIT ||
      StrLen(source)!=size || ThFindTool(name)>=0 || th_tool_count>=TH_TOOL_COUNT) {
    ThReply(TH_BAD_REQUEST);
    return;
  }
  scope=ThCompileTool(source,&entry);
  if (!scope) {
    ThReply(TH_TOOL_COMPILE_ERROR,th_stdout,th_stdout_size);
    return;
  }
  StrPrint(path,"C:/Home/Tools/%s.HC",name);
  if (!FileWrite(path,source,size)) {
    HashTableDel(scope);
    ThReply(TH_FAILURE);
    return;
  }
  slot=th_tool_count++;
  StrCpy(th_tools[slot].name,name);
  th_tools[slot].call=entry;
  th_tools[slot].scope=scope;
  ThReply(TH_OK);
}

U0 ThDropTool(I64 slot)
{
  I64 i;
  HashTableDel(th_tools[slot].scope);
  for (i=slot;i+1<th_tool_count;i++)
    MemCpy(&th_tools[i],&th_tools[i+1],sizeof(CThTool));
  th_tool_count--;
  MemSet(&th_tools[th_tool_count],0,sizeof(CThTool));
}

U0 ThDropWorkerTools(CTask *worker)
{
  I64 slot=th_tool_count;
  while (slot--)
    if (th_tools[slot].owner==worker)
      ThDropTool(slot);
}

U0 ThRemoveTool(U8 *name,I64 n)
{
  I64 slot=ThFindTool(name);
  U8 path[64];
  if (!ThToolId(name) || StrLen(name)!=n || slot<0 || !th_tools[slot].scope) {
    ThReply(TH_BAD_REQUEST);
    return;
  }
  StrPrint(path,"C:/Home/Tools/%s.HC",name);
  if (!Del(path)) {
    ThReply(TH_FAILURE);
    return;
  }
  ThDropTool(slot);
  ThReply(TH_OK);
}
