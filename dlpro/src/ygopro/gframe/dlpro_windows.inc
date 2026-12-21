// DLPRO Windows entry point for the portable fork of YGOPro.
// The embedded WebView2 opens the same local document as the standalone build.
// Only filenames for numbered pictures and numeric .ydk data from this directory
// pass to the renderer. There is no RPC endpoint, network play or embedded server.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <ole2.h>
#include <shlwapi.h>
#include <shellapi.h>
#include <WebView2.h>
#include "WebView2Uuid.h"
#include <string>
#include <vector>
#include <cstdint>
#include <algorithm>
namespace dl {
using std::wstring;
static HWND host;
static ICoreWebView2Controller* controller;
static ICoreWebView2* view;
static wstring dir, page, uri, opening, dataPath;
static bool test=false, checkImages=false, done=false;
static constexpr UINT Finish=WM_APP+42;
static int result=0;
static void fail(int code) {
  if(done)return;
  if(!test) {
    if(code==2)MessageBoxW(host,L"请将 DLPRO.html 和 DLPRO.exe 放在同一个目录。",L"DLPRO",MB_ICONWARNING);
    else{
      MessageBoxW(host,L"未能启动 WebView2。将使用系统浏览器打开本地 DLPRO.html。",L"DLPRO",MB_ICONINFORMATION);
      ShellExecuteW(host,L"open",page.c_str(),nullptr,dir.c_str(),SW_SHOWNORMAL);
    }
  }
  PostMessageW(host,Finish,code,0);
}
static bool present(const wstring& file) {
  auto f=GetFileAttributesW(file.c_str());
  return f!=INVALID_FILE_ATTRIBUTES&&!(f&FILE_ATTRIBUTE_DIRECTORY);
}
static wstring json(const wstring& text){
  wstring s=L"\"";
  for(auto c:text){
    if(c>=32&&c<127&&c!=L'\\'&&c!=L'"'&&c!=L'<'&&c!=L'>'&&c!=L'&')s+=c;
    else{wchar_t b[12];swprintf(b,12,L"\\u%04x",static_cast<unsigned>(c));s+=b;}
  }
  return s+L"\"";
}
template <typename Fn> void files(const wstring& pattern,Fn use) {
  WIN32_FIND_DATAW d{};
  HANDLE h=FindFirstFileW((dir+pattern).c_str(),&d);
  if(h==INVALID_HANDLE_VALUE)return;
  do{
    if(!(d.dwFileAttributes&(FILE_ATTRIBUTE_DIRECTORY|FILE_ATTRIBUTE_REPARSE_POINT)))use(wstring(d.cFileName));
  }while(FindNextFileW(h,&d));
  FindClose(h);
}
static wstring images(){
  wstring str=L"{";
  for(wstring folder:{L"pics/",L"expansions/pics/"}){
    files(folder+L"*",[&](const wstring& file){
      auto dot=file.find(L'.');
      if(dot==wstring::npos||!dot||dot>9||file.find_first_not_of(L"0123456789")!=dot)return;
      auto ext=file.substr(dot);
      if(_wcsicmp(ext.c_str(),L".jpg")&&_wcsicmp(ext.c_str(),L".jpeg")&&_wcsicmp(ext.c_str(),L".webp")&&_wcsicmp(ext.c_str(),L".png")&&_wcsicmp(ext.c_str(),L".avif"))return;
      if(str.size()>1)str+=L",";
      str+=json(std::to_wstring(wcstoul(file.c_str(),nullptr,10)))+L":"+json(folder+file);
    });
  }
  return str+L"}";
}
static wstring readDeck(const wstring& filename){
  if(filename.empty()||_wcsicmp(PathFindExtensionW(filename.c_str()),L".ydk"))return L"null";
  HANDLE f=CreateFileW(filename.c_str(),GENERIC_READ,FILE_SHARE_READ,nullptr,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,nullptr);
  if(f==INVALID_HANDLE_VALUE)return L"null";
  LARGE_INTEGER n{};
  if(!GetFileSizeEx(f,&n)||n.QuadPart<=0||n.QuadPart>65536){CloseHandle(f);return L"null";}
  std::string text(static_cast<size_t>(n.QuadPart),0);DWORD actual=0;
  bool ok=ReadFile(f,text.data(),static_cast<DWORD>(text.size()),&actual,nullptr);
  CloseHandle(f);
  if(!ok||actual!=text.size())return L"null";
  std::string::size_type cursor=text.rfind("\xef\xbb\xbf",0)==0?3:0;
  wstring cards=L"[";
  int num=0;
  while(cursor<text.size()){
    auto end=text.find('\n',cursor);if(end==std::string::npos)end=text.size();
    auto line=text.substr(cursor,end-cursor);cursor=end+1;
    auto s=line.find_first_not_of(" \t\r");if(s==std::string::npos)continue;
    if(line[s]=='!')break;
    if(line[s]=='#')continue;
    auto t=line.find_last_not_of(" \t\r");line=line.substr(s,t-s+1);
    if(line.size()>9||line.find_first_not_of("0123456789")!=std::string::npos||num>=100)return L"null";
    if(num++)cards+=L",";
    cards+=std::to_wstring(std::strtoul(line.c_str(),nullptr,10));
  }
  if(!num)return L"null";
  wstring name=PathFindFileNameW(filename.c_str());name.resize(name.size()-4);
  return L"{\"name\":"+json(name)+L",\"cards\":"+cards+L"]}";
}
static wstring decks(){
  wstring str=L"[";int count=0;
  files(L"deck\\*.ydk",[&](const wstring& file){
    if(count>=300)return;
    auto data=readDeck(dir+L"deck\\"+file);if(data==L"null")return;
    if(count++)str+=L",";
    str+=data;
  });
  return str+L"]";
}
// IUnknown for completion and event handlers. WebView2 owns a reference while subscribed.
template<class Interface,class Arg1,class Arg2> class Call final: public Interface {
  LONG refs=1;
  HRESULT (*fn)(Arg1,Arg2);
public:
  explicit Call(HRESULT (*callback)(Arg1,Arg2)):fn(callback){}
  HRESULT STDMETHODCALLTYPE QueryInterface(REFIID iid,void** out) override{
    if(!out)return E_POINTER;
    *out=nullptr;
    if(iid==IID_IUnknown||iid==__uuidof(Interface)){
      *out=static_cast<Interface*>(this);AddRef();return S_OK;
    }
    return E_NOINTERFACE;
  }
  ULONG STDMETHODCALLTYPE AddRef()override{return InterlockedIncrement(&refs);}
  ULONG STDMETHODCALLTYPE Release()override{auto n=InterlockedDecrement(&refs);if(!n)delete this;return n;}
  HRESULT STDMETHODCALLTYPE Invoke(Arg1 a,Arg2 b) override{return done?S_OK:fn(a,b);}
};
template<class Interface,class Arg1,class Arg2> static auto handler(HRESULT(*fn)(Arg1,Arg2)){
 return new Call<Interface,Arg1,Arg2>(fn);
}
static void resize(){
  if(controller){RECT bounds{};GetClientRect(host,&bounds);controller->put_Bounds(bounds);}
}
static HRESULT external(ICoreWebView2*,ICoreWebView2NewWindowRequestedEventArgs* ev){
  ev->put_Handled(TRUE);
  BOOL user=FALSE;ev->get_IsUserInitiated(&user);
  LPWSTR address=nullptr;
  if(user&&!test&&SUCCEEDED(ev->get_Uri(&address))&&address){
    wstring link=address;
    for(const auto& prefix:{L"https://www.db.yugioh-card.com/",L"https://ygocdb.com/",L"https://www.duellinksmeta.com/",L"https://github.com/",L"https://yugipedia.com/"}){
      if(link.rfind(prefix,0)==0){ShellExecuteW(host,L"open",address,nullptr,nullptr,SW_SHOWNORMAL);break;}
    }
    CoTaskMemFree(address);
  }
  return S_OK;
}
static HRESULT navigating(ICoreWebView2*,ICoreWebView2NavigationStartingEventArgs* ev){
  LPWSTR next=nullptr;
  if(FAILED(ev->get_Uri(&next))||!next)return S_OK;
  if(_wcsnicmp(next,L"file:",5)&&_wcsicmp(next,L"about:blank"))ev->put_Cancel(TRUE);
  CoTaskMemFree(next);
  return S_OK;
}
static HRESULT tested(ICoreWebView2*,ICoreWebView2WebMessageReceivedEventArgs* ev){
 LPWSTR data=nullptr;
 if(test&&SUCCEEDED(ev->TryGetWebMessageAsString(&data))&&data){
   if(!wcscmp(data,L"DLPRO_TEST_OK"))PostMessageW(host,Finish,0,0);
   if(!wcscmp(data,L"DLPRO_TEST_BAD"))PostMessageW(host,Finish,11,0);
   CoTaskMemFree(data);
 }
 return S_OK;
}
static HRESULT prepared(HRESULT status,LPCWSTR){
 if(FAILED(status)||FAILED(view->Navigate(uri.c_str())))fail(8);
 return S_OK;
}
static HRESULT inView(HRESULT status,ICoreWebView2Controller* control){
 if(FAILED(status)||!control){fail(6);return S_OK;}
 controller=control;
 controller->AddRef();
 if(FAILED(controller->get_CoreWebView2(&view))||!view){fail(7);return S_OK;}
 resize();
 controller->put_IsVisible(TRUE);
 ICoreWebView2Settings* opts=nullptr;
 if(SUCCEEDED(view->get_Settings(&opts))){
   opts->put_IsStatusBarEnabled(FALSE);
   opts->put_AreDevToolsEnabled(FALSE);
   opts->put_IsWebMessageEnabled(test?TRUE:FALSE);
   opts->put_AreHostObjectsAllowed(FALSE);
   opts->Release();
 }
 EventRegistrationToken token{};
 auto* newWindow=handler<ICoreWebView2NewWindowRequestedEventHandler>(external);
 view->add_NewWindowRequested(newWindow,&token);newWindow->Release();
 auto* nav=handler<ICoreWebView2NavigationStartingEventHandler>(navigating);
 view->add_NavigationStarting(nav,&token);nav->Release();
 wstring init=L"if(window===top&&location.protocol==='file:'){window.DLPRO_DESKTOP={pics:"+images()+L",decks:"+decks()+L",open:"+readDeck(opening)+L"};";
 if(test){
   auto* event=handler<ICoreWebView2WebMessageReceivedEventHandler>(tested);
   view->add_WebMessageReceived(event,&token);event->Release();
   init+=LR"JS(
     localStorage.setItem('DLPRO.card-ref.v1',window.DLPRO_DESKTOP.verifyImages?'ygopro':'offline');
     window.addEventListener('error',function(){chrome.webview.postMessage('DLPRO_TEST_BAD')});
     window.addEventListener('DOMContentLoaded',()=>{
       let stage=0
       let timer=setInterval(()=>{
         const q=x=>document.querySelector(x)
         if(stage===0){
           if(!q('#deckpane'))return
           if(DLPRO_DESKTOP.pics[89631139]&&!q('[data-pic="89631139"][data-origin="desktop"]'))return
           if(DLPRO_DESKTOP.decks.length&&!q('[data-op="folderDeck"]'))return
           q('[data-op="config"]').click()
           for(const id of [8240199,89631139,80326401,24299458])q('[data-op="pick"][data-v="0:'+id+'"]').click()
           q('#place').value='yes'
           q('[data-op="start"]').click()
           stage=1
         }else if(stage===1){
           const card=q('.myHand [data-v="0:2:0"]')
           if(!card)return
           if(DLPRO_DESKTOP.verifyImages&&document.querySelectorAll('.myHand [data-origin="ref"] img').length!==4)return
           card.click()
           const action=q('[data-op="cardMove"][data-action="0"]')
           if(!action){chrome.webview.postMessage('DLPRO_TEST_BAD');return}
           action.click()
           stage=2
         }else{
           const monster=q('.arena .faceUp [data-pic="8240199"]')
           if(!monster||DLPRO_DESKTOP.verifyImages&&!monster.querySelector('img'))return
           clearInterval(timer)
           let ok=document.querySelectorAll('.myHand .handcard').length===3&&!!q('#prompt')
           chrome.webview.postMessage(ok?'DLPRO_TEST_OK':'DLPRO_TEST_BAD')
         }
       },180);
     });
   )JS";
   if(checkImages){
     const auto pos=init.find(L"localStorage.setItem(");
     if(pos!=wstring::npos)init.insert(pos,L"window.DLPRO_DESKTOP.verifyImages=true;");
   }
 }
 init+=L"}";
 auto* callback=handler<ICoreWebView2AddScriptToExecuteOnDocumentCreatedCompletedHandler>(prepared);
 auto hr=view->AddScriptToExecuteOnDocumentCreated(init.c_str(),callback);callback->Release();
 if(FAILED(hr))fail(8);
 return S_OK;
}
static HRESULT inEnvironment(HRESULT status,ICoreWebView2Environment* env){
 if(FAILED(status)||!env){ fail(5);return S_OK; }
 auto* cb=handler<ICoreWebView2CreateCoreWebView2ControllerCompletedHandler>(inView);
 auto hr=env->CreateCoreWebView2Controller(host,cb);
 cb->Release();
 if(FAILED(hr))fail(6);
 return S_OK;
}
static LRESULT CALLBACK mainProc(HWND w,UINT msg,WPARAM a,LPARAM b){
 switch(msg){
 case WM_SIZE:resize();return 0;
 case WM_MOVE:if(controller)controller->NotifyParentWindowPositionChanged();return 0;
 case WM_SETFOCUS:if(controller)controller->MoveFocus(COREWEBVIEW2_MOVE_FOCUS_REASON_PROGRAMMATIC);return 0;
 case WM_GETMINMAXINFO:{
  auto m=reinterpret_cast<MINMAXINFO*>(b);
  m->ptMinTrackSize={840,560};return 0;
 }
 case WM_DPICHANGED:{
  auto* rect=reinterpret_cast<const RECT*>(b);
  SetWindowPos(w,nullptr,rect->left,rect->top,rect->right-rect->left,rect->bottom-rect->top,SWP_NOACTIVATE|SWP_NOZORDER);return 0;
 }
 case WM_TIMER:if(test){PostMessageW(w,Finish,12,0);return 0;}break;
 case Finish:result=static_cast<int>(a);DestroyWindow(w);return 0;
 case WM_DESTROY:
   done=true;
   if(controller)controller->Close();
   if(view)view->Release();
   if(controller)controller->Release();
   view=nullptr;controller=nullptr;
   PostQuitMessage(result);return 0;
 }
 return DefWindowProcW(w,msg,a,b);
}
static int start(HINSTANCE h,int show){
 wchar_t executable[32768]{};
 if(!GetModuleFileNameW(nullptr,executable,32768))return 1;
 dir=executable;dir.resize(dir.find_last_of(L"\\/")+1);
 page=dir+L"DLPRO.html";
 int argc=0;
 auto args=CommandLineToArgvW(GetCommandLineW(),&argc);
 for(int i=1;i<argc;i++){
  if(!wcscmp(args[i],L"--self-test"))test=true;
  else if(!wcscmp(args[i],L"--check-online"))test=checkImages=true;
  else if(!_wcsicmp(PathFindExtensionW(args[i]),L".ydk")){
   wchar_t full[32768]{};
   auto n=GetFullPathNameW(args[i],32768,full,nullptr);
   if(n&&n<32768)opening=full;
  }
 }
 if(args)LocalFree(args);
 dataPath=dir+(test?L"TestProfile":L"UserData");
 if(!CreateDirectoryW(dataPath.c_str(),nullptr)&&GetLastError()!=ERROR_ALREADY_EXISTS){
   if(!test)ShellExecuteW(nullptr,L"open",page.c_str(),nullptr,nullptr,SW_SHOWNORMAL);
   return 4;
 }
 wchar_t address[32768]{};DWORD size=32768;
 if(FAILED(UrlCreateFromPathW(page.c_str(),address,&size,0)))return 2;
 uri=address;
 SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
 if(FAILED(CoInitializeEx(nullptr,COINIT_APARTMENTTHREADED)))return 3;
 WNDCLASSEXW wc{sizeof(wc)};
 wc.lpfnWndProc=mainProc;wc.hInstance=h;
 wc.hIcon=LoadIconW(h,MAKEINTRESOURCEW(1));wc.hIconSm=wc.hIcon;
 wc.hCursor=LoadCursorW(nullptr,IDC_ARROW);wc.lpszClassName=L"DLProLocalDeckStudio";
 wc.hbrBackground=CreateSolidBrush(RGB(13,17,25));
 RegisterClassExW(&wc);
 RECT screen{};SystemParametersInfoW(SPI_GETWORKAREA,0,&screen,0);
 const int sw=screen.right-screen.left,sh=screen.bottom-screen.top;
 const int width=std::min(1530,sw-40),height=std::min(1020,sh-48);
 host=CreateWindowExW(0,wc.lpszClassName,L"DLPRO  ·  国际服练牌室",WS_OVERLAPPEDWINDOW,
  screen.left+(sw-width)/2,screen.top+(sh-height)/2,width,height,nullptr,nullptr,h,nullptr);
 if(!host)return 3;
 if(test)SetTimer(host,1,55000,nullptr);
 else ShowWindow(host,show==SW_HIDE?SW_SHOWNORMAL:show);
 auto loader=LoadLibraryExW((dir+L"WebView2Loader.dll").c_str(),nullptr,LOAD_LIBRARY_SEARCH_SYSTEM32|LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR);
 using CreateEnv=HRESULT(STDAPICALLTYPE*)(PCWSTR,PCWSTR,ICoreWebView2EnvironmentOptions*,ICoreWebView2CreateCoreWebView2EnvironmentCompletedHandler*);
 auto create=loader?reinterpret_cast<CreateEnv>(GetProcAddress(loader,"CreateCoreWebView2EnvironmentWithOptions")):nullptr;
 if(!present(page))fail(2);
 else if(!create)fail(4);
 else{
   auto* callback=handler<ICoreWebView2CreateCoreWebView2EnvironmentCompletedHandler>(inEnvironment);
   auto hr=create(nullptr,dataPath.c_str(),nullptr,callback);callback->Release();
   if(FAILED(hr))fail(5);
 }
 MSG msg{};
 while(GetMessageW(&msg,nullptr,0,0)>0){TranslateMessage(&msg);DispatchMessageW(&msg);}
 CoUninitialize();
 if(loader)FreeLibrary(loader);
 return static_cast<int>(msg.wParam);
}
}
int WINAPI wWinMain(HINSTANCE h,HINSTANCE,PWSTR,int show){return dl::start(h,show);}

