// Keep the task hooks available for diagnostics without starting user sessions.
U0 UserStartUp()
{
  DocTermNew;
}

U0 SrvStartUp()
{
  DocTermNew;
}

#include "C:/Home/HarnessDaemon.HC"
ThStart;
