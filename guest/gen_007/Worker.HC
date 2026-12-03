#define TH_TASK_TIMEOUT 5
#define TH_EXEC_DEFAULT_MS 5000
#define TH_EXEC_MAX_MS 120000

CTask *th_worker=NULL;
U8 *th_work_source=NULL;
U8 th_work_status;
Bool th_work_done=FALSE,th_work_expired=FALSE;
I64 th_work_deadline;
U0 (*th_prior_timer)(CTask *);

// TempleOS resumes non-idle tasks on a timer IRQ unless they are suspended.
U0 ThWatchdogTick(CTask *task)
{
  if (th_prior_timer)
    (*th_prior_timer)(task);
  if (task==th_worker && th_work_source && cnts.jiffies>=th_work_deadline) {
    th_work_expired=TRUE;
    LBts(&task->task_flags,TASKf_SUSPENDED);
  }
}
I64 th_recoveries=0,th_recovery_us=0;

U0 ThExecWorker(U8 *)
{
  while (TRUE) {
    if (th_work_source) {
      th_capture=Fs;
      th_work_status=ThEvaluate(th_work_source);
      th_capture=NULL;
      th_work_source=NULL;
      th_work_done=TRUE;
    } else
      Yield;
  }
}

U0 ThExecute(U8 *source,I64 timeout_ms=TH_EXEC_DEFAULT_MS)
{
  F64 detected;
  U8 report[96];

  th_stdout_size=0;
  th_stdout_short=FALSE;
  th_work_done=FALSE;
  th_work_expired=FALSE;
  th_work_deadline=cnts.jiffies+timeout_ms*JIFFY_FREQ/1000;
  th_work_source=source;
  if (!TaskValidate(th_worker))
    th_worker=Spawn(&ThExecWorker,NULL,"TH Exec",-1,Fs);
  th_prior_timer=Gs->profiler_timer_irq;
  Gs->profiler_timer_irq=&ThWatchdogTick;
  while (!th_work_done && !th_work_expired && TaskValidate(th_worker) &&
      cnts.jiffies<th_work_deadline)
    Yield;
  Gs->profiler_timer_irq=th_prior_timer;
  if (th_work_done) {
    ThCaptureReply(th_work_status);
    return;
  }
  detected=tS;
  th_capture=NULL;
  if (Kill(th_worker))
    th_recoveries++;
  th_worker=NULL;
  th_work_source=NULL;
  th_recovery_us=(tS-detected)*1000000;
  StrPrint(report,"timeout_ms=%d\nrecovery_us=%d\n",timeout_ms,th_recovery_us);
  ThReply(TH_TASK_TIMEOUT,report,StrLen(report));
}
