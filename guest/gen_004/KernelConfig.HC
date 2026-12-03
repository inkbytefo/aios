CKCfg *KCfgNew()
{
  CKCfg *c=CAlloc(sizeof(CKCfg));
  c->add_dev=DocNew;
  c->home_dir=StrNew("::/Home");
  c->boot_drv_let='C';
  c->dsk_cache_size_exp=StrNew("ThKernelCacheBudget");
  c->opts[CFG_MOUNT_IDE_AUTO]=TRUE;
  c->mount_ide_auto_hd_let='C';
  c->mount_ide_auto_cd_let='T';
  return c;
}
