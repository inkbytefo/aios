// Full-frame COM1 observability console, drawn by the daemon when the wire is idle.
#define TH_DASH_BG BLUE
#define TH_DASH_PANEL BLACK
#define TH_DASH_LINE DKGRAY
#define TH_DASH_ACCENT CYAN

CDC *th_canvas=NULL;
F64 th_next_redraw=0;
U8 *th_generation="GEN 002";

U0 ThDashboard()
{
  CDC *dc;
  I64 free_bytes,total_bytes,width;
  CBGR48 ink;
  if (tS<th_next_redraw)
    return;
  th_next_redraw=tS+0.75;
  if (!th_canvas) {
    th_canvas=DCNew(GR_WIDTH,GR_HEIGHT);
    ink.b=0x3000; ink.g=0x2000; ink.r=0x1400; ink.pad=0;
    GrPaletteColorSet(TH_DASH_BG,ink);
    ink.b=0x4900; ink.g=0xC500; ink.r=0xF300;
    GrPaletteColorSet(TH_DASH_ACCENT,ink);
    VGAFlush;
  }
  dc=th_canvas;
  free_bytes=MaxI64(ThLargestRun(sys_code_bp),ThLargestRun(sys_data_bp));
  total_bytes=sys_code_bp->alloced_u8s;
  if (sys_data_bp)
    total_bytes+=sys_data_bp->alloced_u8s;

  dc->color=TH_DASH_BG;
  GrRect(dc,0,0,640,480);
  dc->color=TH_DASH_ACCENT;
  GrRect(dc,32,40,36,3);
  GrPrint(dc,32,60,"T E M P L E   A I - O S");
  GrPrint(dc,536,60,"%s",th_generation);
  dc->color=LTGRAY;
  GrPrint(dc,32,84,"COM1 TELEMETRY   /   TEMPLEOS %5.3f",sys_os_version);

  dc->color=TH_DASH_PANEL;
  GrRect(dc,32,127,576,84);
  GrRect(dc,32,228,576,84);
  GrRect(dc,32,329,576,78);
  dc->color=TH_DASH_ACCENT;
  GrPrint(dc,48,142,"MEMORY");
  GrPrint(dc,48,243,"SERIAL");
  GrPrint(dc,48,344,"RUNTIME");
  dc->color=WHITE;
  GrPrint(dc,48,165,"%d MiB contiguous free  /  %d MiB pool",
          free_bytes>>20,total_bytes>>20);
  GrPrint(dc,48,266,"%d frames   %d CRC rejects   status %d",
          th_requests,th_crc_errors,th_last_status);
  GrPrint(dc,48,367,"%d tasks   %5.1f s uptime   HolyC JIT",ThTaskCount,tS);
  dc->color=TH_DASH_LINE;
  GrRect(dc,48,190,544,5);
  dc->color=TH_DASH_ACCENT;
  if (total_bytes) {
    width=544*free_bytes/total_bytes;
    GrRect(dc,48,190,width,5);
  }
  dc->color=LTGRAY;
  GrPrint(dc,32,440,"READY  /  COM1 0x3F8  /  CRC32  /  DISK BOOT");

  DCBlotColor4(gr.dc1->body,dc->body,gr.dc_cache->body,GR_WIDTH*GR_HEIGHT>>3);
  GrUpdateVGAGraphics;
}
