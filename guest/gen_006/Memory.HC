// Pool capacity and usage share the kernel's page allocator accounting.
U0 ThPoolStats(I64 *stats)
{
  stats[0]=sys_code_bp->alloced_u8s;
  stats[1]=MaxI64(ThLargestRun(sys_code_bp),ThLargestRun(sys_data_bp));
  stats[2]=sys_code_bp->used_u8s;
  if (sys_data_bp) {
    stats[0]+=sys_data_bp->alloced_u8s;
    stats[2]+=sys_data_bp->used_u8s;
  }
}
