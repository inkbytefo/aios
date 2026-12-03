U0 UserStartUp()
{
  DocTermNew;
}

U0 SrvStartUp()
{
  DocTermNew;
}

#include "C:/Home/HarnessDaemon.HC"
#include "C:/Home/Dashboard.HC"
th_idle=&ThDashboard;
ThStart;
