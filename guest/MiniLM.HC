// THLM1 Llama2-style decoder. All activations and row scales use F64.
#define ML_MAX_VOCAB 4096
#define ML_MAX_PROMPT 480
#define ML_MAX_OUTPUT 128
#define ML_MAX_TEXT 6144

class CMlMat
{
  F64 *scale;
  I8 *value;
  I64 rows,cols;
};

class CMlToken
{
  F64 score;
  U8 *piece;
  I64 size;
};

class CMlState
{
  F64 *x,*hidden,*projected,*gate,*up,*q,*key,*value,*attention,*logits;
};

U8 *ml_blob=NULL;
I64 ml_dim,ml_hidden,ml_layers,ml_heads,ml_kv_heads,ml_vocab,ml_seq,ml_tied;
I64 ml_head,ml_kv,ml_generated,ml_scratch,ml_text_size,ml_piece_limit;
F64 ml_speed;
U8 ml_text[ML_MAX_TEXT];
F64 *ml_att_norm,*ml_ff_norm,*ml_final_norm;
CMlToken ml_tokens[ML_MAX_VOCAB];
CMlMat ml_emb,ml_q,ml_k,ml_v,ml_o,ml_w1,ml_w2,ml_w3,ml_cls;

U8 *MlTake(U8 **cursor,U8 *end,I64 bytes)
{
  U8 *p=*cursor;
  if (bytes<0 || bytes>end-p)
    throw('MLPACK');
  *cursor=p+bytes;
  return p;
}

U0 MlReadMat(CMlMat *out,U8 **p,U8 *end,I64 rows,I64 cols)
{
  out->rows=rows;
  out->cols=cols;
  out->scale=MlTake(p,end,rows*8);
  out->value=MlTake(p,end,rows*cols);
}

Bool MlLoad()
{
  U8 *blob,*p,*end;
  I64 bytes,i,n;
  if (ml_blob)
    return TRUE;
  blob=FileRead("C:/Home/Models/minilm.bin",&bytes);
  if (!blob)
    return FALSE;
  try {
    if (bytes<40 || MemCmp(blob,"THLM1",5))
      throw('MLPACK');
    p=blob+8;
    end=blob+bytes;
    ml_dim=*(p(U32 *))++;
    ml_hidden=*(p(U32 *))++;
    ml_layers=*(p(U32 *))++;
    ml_heads=*(p(U32 *))++;
    ml_kv_heads=*(p(U32 *))++;
    ml_vocab=*(p(U32 *))++;
    ml_seq=*(p(U32 *))++;
    ml_tied=*(p(U32 *))++;
    if (ml_dim<2 || ml_dim>256 || ml_hidden<1 || ml_hidden>1024 ||
        ml_layers<1 || ml_layers>16 || ml_heads<1 || ml_heads>32 ||
        ml_kv_heads<1 || ml_kv_heads>ml_heads || ml_vocab<259 ||
        ml_vocab>ML_MAX_VOCAB || ml_seq<2 || ml_seq>1024 || ml_tied>1)
      throw('MLPACK');
    ml_head=ml_dim/ml_heads;
    ml_kv=ml_head*ml_kv_heads;
    if (ml_dim%ml_heads || ml_head&1 || ml_heads%ml_kv_heads)
      throw('MLPACK');
    MlReadMat(&ml_emb,&p,end,ml_vocab,ml_dim);
    ml_att_norm=MlTake(&p,end,8*ml_layers*ml_dim);
    MlReadMat(&ml_q,&p,end,ml_layers*ml_dim,ml_dim);
    MlReadMat(&ml_k,&p,end,ml_layers*ml_kv,ml_dim);
    MlReadMat(&ml_v,&p,end,ml_layers*ml_kv,ml_dim);
    MlReadMat(&ml_o,&p,end,ml_layers*ml_dim,ml_dim);
    ml_ff_norm=MlTake(&p,end,8*ml_layers*ml_dim);
    MlReadMat(&ml_w1,&p,end,ml_layers*ml_hidden,ml_dim);
    MlReadMat(&ml_w2,&p,end,ml_layers*ml_dim,ml_hidden);
    MlReadMat(&ml_w3,&p,end,ml_layers*ml_hidden,ml_dim);
    ml_final_norm=MlTake(&p,end,8*ml_dim);
    if (ml_tied)
      MemCpy(&ml_cls,&ml_emb,sizeof(CMlMat));
    else
      MlReadMat(&ml_cls,&p,end,ml_vocab,ml_dim);
    ml_piece_limit=0;
    for (i=0;i<ml_vocab;i++) {
      ml_tokens[i].score=*MlTake(&p,end,8)(F64 *);
      n=*MlTake(&p,end,4)(U32 *);
      if (n>128)
        throw('MLPACK');
      ml_tokens[i].size=n;
      ml_piece_limit=MaxI64(ml_piece_limit,n);
      ml_tokens[i].piece=MlTake(&p,end,n);
    }
    if (p!=end)
      throw('MLPACK');
    ml_blob=blob;
  } catch {
    Fs->catch_except=TRUE;
    Free(blob);
    return FALSE;
  }
  return TRUE;
}

I64 MlLookup(U8 *piece,I64 size)
{
  I64 id;
  for (id=0;id<ml_vocab;id++)
    if (ml_tokens[id].size==size && !MemCmp(piece,ml_tokens[id].piece,size))
      return id;
  return -1;
}

I64 MlEncode(U8 *prompt,I64 bytes,I64 *tokens)
{
  I64 n=1,i=0,j,k,id,best_at,best_id,left,right,a,b;
  F64 best_score;
  U8 pair[256];
  tokens[0]=1;
  if (bytes)
    tokens[n++]=MlLookup(" ",1);
  while (i<bytes) {
    j=i+1;
    while (j<bytes && j-i<4 && (prompt[j]&0xC0)==0x80)
      j++;
    id=MlLookup(prompt+i,j-i);
    if (id>=0)
      tokens[n++]=id;
    else
      for (k=i;k<j;k++)
        tokens[n++]=prompt[k]+3;
    i=j;
  }
  while (TRUE) {
    best_at=-1;
    best_id=-1;
    best_score=-1e10;
    for (i=0;i<n-1;i++) {
      left=tokens[i];
      right=tokens[i+1];
      a=ml_tokens[left].size;
      b=ml_tokens[right].size;
      MemCpy(pair,ml_tokens[left].piece,a);
      MemCpy(pair+a,ml_tokens[right].piece,b);
      id=MlLookup(pair,a+b);
      if (id>=0 && ml_tokens[id].score>best_score) {
        best_score=ml_tokens[id].score;
        best_at=i;
        best_id=id;
      }
    }
    if (best_at<0)
      return n;
    tokens[best_at]=best_id;
    for (i=best_at+1;i<n-1;i++)
      tokens[i]=tokens[i+1];
    n--;
  }
}

U0 MlNorm(F64 *out,F64 *x,F64 *scale)
{
  I64 i;
  F64 sum=0;
  for (i=0;i<ml_dim;i++)
    sum+=x[i]*x[i];
  sum=1/Sqrt(sum/ml_dim+1e-5);
  for (i=0;i<ml_dim;i++)
    out[i]=x[i]*sum*scale[i];
}

U0 MlMul(F64 *out,CMlMat *mat,I64 row,I64 count,F64 *x)
{
  I64 i,j,cols=mat->cols;
  I8 *weight=mat->value+row*cols;
  F64 sum;
  for (i=0;i<count;i++) {
    sum=0;
    for (j=0;j<cols;j++)
      sum+=x[j]*weight[j];
    out[i]=sum*mat->scale[row+i];
    weight+=cols;
  }
}

U0 MlRope(F64 *vector,I64 size,I64 pos)
{
  I64 i;
  F64 angle,lo,hi,c,s;
  for (i=0;i<size;i+=2) {
    angle=pos/Pow(10000.0,ToF64(i%ml_head)/ml_head);
    c=Cos(angle);
    s=Sin(angle);
    lo=vector[i];
    hi=vector[i+1];
    vector[i]=lo*c-hi*s;
    vector[i+1]=lo*s+hi*c;
  }
}

U0 MlSoftmax(F64 *v,I64 count)
{
  I64 i;
  F64 biggest=v[0],total=0;
  for (i=1;i<count;i++)
    if (v[i]>biggest)
      biggest=v[i];
  for (i=0;i<count;i++) {
    v[i]=Exp(v[i]-biggest);
    total+=v[i];
  }
  for (i=0;i<count;i++)
    v[i]/=total;
}

U0 MlAttention(CMlState *s,F64 *keys,F64 *values,I64 pos)
{
  I64 h,t,i,kv_head;
  F64 *q,*key,*value,*out,score,scale=1/Sqrt(ml_head);
  for (h=0;h<ml_heads;h++) {
    kv_head=h/(ml_heads/ml_kv_heads);
    q=s->q+h*ml_head;
    out=s->hidden+h*ml_head;
    for (t=0;t<=pos;t++) {
      key=keys+t*ml_kv+kv_head*ml_head;
      score=0;
      for (i=0;i<ml_head;i++)
        score+=q[i]*key[i];
      s->attention[t]=score*scale;
    }
    MlSoftmax(s->attention,pos+1);
    for (i=0;i<ml_head;i++)
      out[i]=0;
    for (t=0;t<=pos;t++) {
      value=values+t*ml_kv+kv_head*ml_head;
      for (i=0;i<ml_head;i++)
        out[i]+=s->attention[t]*value[i];
    }
  }
}

U0 MlForward(CMlState *s,I64 token,I64 pos)
{
  I64 layer,i,cache_offset;
  F64 *keys,*values,*key,*value;
  for (i=0;i<ml_dim;i++)
    s->x[i]=ml_emb.value[token*ml_dim+i]*ml_emb.scale[token];
  for (layer=0;layer<ml_layers;layer++) {
    cache_offset=layer*ml_seq*ml_kv;
    keys=s->key+cache_offset;
    values=s->value+cache_offset;
    key=keys+pos*ml_kv;
    value=values+pos*ml_kv;
    MlNorm(s->hidden,s->x,ml_att_norm+layer*ml_dim);
    MlMul(s->q,&ml_q,layer*ml_dim,ml_dim,s->hidden);
    MlMul(key,&ml_k,layer*ml_kv,ml_kv,s->hidden);
    MlMul(value,&ml_v,layer*ml_kv,ml_kv,s->hidden);
    MlRope(s->q,ml_dim,pos);
    MlRope(key,ml_kv,pos);
    MlAttention(s,keys,values,pos);
    MlMul(s->projected,&ml_o,layer*ml_dim,ml_dim,s->hidden);
    for (i=0;i<ml_dim;i++)
      s->x[i]+=s->projected[i];

    MlNorm(s->hidden,s->x,ml_ff_norm+layer*ml_dim);
    MlMul(s->gate,&ml_w1,layer*ml_hidden,ml_hidden,s->hidden);
    MlMul(s->up,&ml_w3,layer*ml_hidden,ml_hidden,s->hidden);
    for (i=0;i<ml_hidden;i++)
      s->gate[i]=s->gate[i]/(1+Exp(-s->gate[i]))*s->up[i];
    MlMul(s->projected,&ml_w2,layer*ml_dim,ml_dim,s->gate);
    for (i=0;i<ml_dim;i++)
      s->x[i]+=s->projected[i];
  }
  MlNorm(s->hidden,s->x,ml_final_norm);
  MlMul(s->logits,&ml_cls,0,ml_vocab,s->hidden);
}

I64 MlSample(F64 *logits,F64 temperature)
{
  I64 i,maximum=0;
  F64 draw;
  if (!temperature) {
    for (i=1;i<ml_vocab;i++)
      if (logits[i]>logits[maximum])
        maximum=i;
    return maximum;
  }
  for (i=0;i<ml_vocab;i++)
    logits[i]/=temperature;
  MlSoftmax(logits,ml_vocab);
  draw=Rand;
  for (i=0;i<ml_vocab-1;i++) {
    draw-=logits[i];
    if (draw<=0)
      return i;
  }
  return ml_vocab-1;
}

U0 MlDrawPiece(U8 *p,I64 n)
{
  MemCpy(ml_text+ml_text_size,p,n);
  ml_text_size+=n;
}

U0 MlPanel(CDC *dc)
{
  U8 line[73];
  I64 i,j,n,start=MaxI64(0,ml_text_size-140);
  U8 ch;
  dc->color=BLACK;
  GrRect(dc,32,315,576,108);
  dc->color=CYAN;
  GrPrint(dc,48,327,"MINI-LM  /  TINYSTORIES 260K");
  dc->color=LTGRAY;
  GrPrint(dc,48,348,"%d tokens  |  %6.1f tok/s  |  %d KiB scratch",
          ml_generated,ml_speed,ml_scratch>>10);
  dc->color=WHITE;
  for (i=0;i<2;i++) {
    n=ClampI64(ml_text_size-start-i*70,0,70);
    if (n) {
      for (j=0;j<n;j++) {
        ch=ml_text[start+i*70+j];
        if (ch<32 || ch>126)
          ch=' ';
        line[j]=ch;
      }
      line[n]=0;
      GrPrint(dc,48,373+i*17,"%s",line);
    }
  }
}

I64 MlRun(U8 *prompt,I64 size,I64 count,F64 temperature)
{
  CMlState s;
  I64 tokens[ML_MAX_PROMPT+2],prompt_count,pos,token,cache_count,i,piece_size;
  U8 *piece,raw_byte,report[48];
  F64 started=tS,*arena;
  if (!MlLoad)
    return -1;
  prompt_count=MlEncode(prompt,size,tokens);
  if (prompt_count+count-1>ml_seq || size+count*ml_piece_limit>ML_MAX_TEXT)
    return -2;
  cache_count=ml_layers*ml_seq*ml_kv;
  ml_scratch=(2*cache_count+4*ml_dim+2*ml_hidden+ml_seq+ml_vocab)*8;
  arena=ThArenaAlloc(ml_scratch);
  if (!arena)
    return -3;
  s.key=arena;
  s.value=s.key+cache_count;
  s.x=s.value+cache_count;
  s.hidden=s.x+ml_dim;
  s.projected=s.hidden+ml_dim;
  s.q=s.projected+ml_dim;
  s.gate=s.q+ml_dim;
  s.up=s.gate+ml_hidden;
  s.attention=s.up+ml_hidden;
  s.logits=s.attention+ml_seq;
  ml_generated=0;
  ml_speed=0;
  ml_text_size=0;
  MlDrawPiece(prompt,size);
  "prompt_tokens=";
  for (i=0;i<prompt_count;i++)
    "%d ",tokens[i];
  "\ntokens=";
  token=tokens[0];
  for (pos=0;pos<prompt_count+count-1;pos++) {
    MlForward(&s,token,pos);
    if (pos+1<prompt_count)
      token=tokens[pos+1];
    else {
      token=MlSample(s.logits,temperature);
      "%d ",token;
      ml_generated++;
      ml_speed=ml_generated/Max(0.000001,tS-started);
      if (th_tool_arg) {
        StrPrint(report,"token_id=%d\n",token);
        ThReply(TH_PROGRESS,report,StrLen(report));
      }
      if (token==1 || token==2)
        break;
      piece=ml_tokens[token].piece;
      piece_size=ml_tokens[token].size;
      if (3<=token<259) {
        raw_byte=token-3;
        piece=&raw_byte;
        piece_size=1;
      }
      MlDrawPiece(piece,piece_size);
      if (th_idle)
        (*th_idle)();
    }
    Yield;
  }
  "\ntokens_per_second=%6.3f\narena_bytes=%d\ntext_hex=",ml_speed,ml_scratch;
  for (i=0;i<ml_text_size;i++)
    "%02X",ml_text[i];
  "\n";
  return ml_generated;
}

I64 MlTool()
{
  U8 *prompt="Once upon a time";
  I64 count=32,size=StrLen(prompt),ret=-4,mark=th_arena_used;
  F64 temperature=0;
  if (th_tool_arg) {
    if (th_tool_arg_size<12)
      return -4;
    count=*th_tool_arg(U16 *);
    size=*(th_tool_arg+2)(U16 *);
    temperature=*(th_tool_arg+4)(F64 *);
    prompt=th_tool_arg+12;
    if (size!=th_tool_arg_size-12 || size>ML_MAX_PROMPT || count<1 ||
        count>ML_MAX_OUTPUT || !(0<=temperature<=5))
      return -4;
  }
  try {
    ret=MlRun(prompt,size,count,temperature);
  } catch {
    Fs->catch_except=TRUE;
    "exception=0x%X\n",Fs->except_ch;
  }
  th_arena_used=mark;
  return ret;
}
