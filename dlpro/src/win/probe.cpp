#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <ole2.h>
#include <shlwapi.h>
#include <WebView2.h>
#include <string>
#include <vector>
int WINAPI wWinMain(HINSTANCE,HINSTANCE,PWSTR,int){
  std::wstring data(GetCommandLineW());
  return data.empty();
}
