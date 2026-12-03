U0 ThStateDump()
{
  U8 report[8192],*out=report;
  I64 stats[3],count=0;
  CTask *task=Fs;
  ThPoolStats(stats);
  out+=StrLen(StrPrint(out,"generation=%s\nuptime_ms=%d\n",th_generation_id,ToI64(tS*1000)));
  out+=StrLen(StrPrint(out,"total_pool_bytes=%d\ncontiguous_free_bytes=%d\nused_pool_bytes=%d\n",
      stats[0],stats[1],stats[2]));
  out+=StrLen(StrPrint(out,"active_task_count=%d\nregistered_tool_count=%d\nframes=%d\ncrc_errors=%d\n",
      ThTaskCount,th_tool_count,th_requests,th_crc_errors));
  out+=StrLen(StrPrint(out,"recoveries=%d\nlast_error_status=%d\nlast_exception=0x%X\n",
      th_recoveries,th_last_error,th_last_exception));
  do {
    out+=StrLen(StrPrint(out,"task.%d=%d,%s\n",count++,task->task_num,task->task_name));
    task=task->next_task;
  } while (task!=Fs && count<64);
  ThReply(TH_OK,report,out-report);
}
