// DLPRO browser port of YGOPro gframe, under YGOPro's GPLv2.
// WebAssembly/WASI reactor only. No process, disk, or network access.
#ifdef DLPRO_PORTABLE
#include "data_manager.h"
#include "deck_manager.h"
#include "deck_con.h"
#include <algorithm>
#include <cstring>
namespace {
using namespace ygo;
constexpr unsigned MAX_CARDS = 1000;
alignas(8) unsigned work[16384];
auto& deck = deckManager.current_deck;
DeckBuilder builder;
auto find_card(unsigned code) {
    const auto& tbl=dataManager.GetDataTable();
    auto it=tbl.find(code);
    return it==tbl.end() ? nullptr : &it->second;
}
void write_deck() {
    work[0]=deck.main.size();
    work[1]=deck.extra.size();
    unsigned i=2;
    for(auto c: deck.main) work[i++]=c->code;
    for(auto c: deck.extra) work[i++]=c->code;
}
}
#define API(name) extern "C" __attribute__((export_name(#name)))
API(dl_buffer) unsigned* dl_buffer() { return work; }
API(dl_register) void dl_register(unsigned code, unsigned alias, unsigned type, unsigned level, int atk, int def) {
    CardDataC c{};
    c.code=code; c.alias=alias; c.type=type; c.level=level; c.attack=atk; c.defense=def;
    dataManager.Put(c);
}
API(dl_set_list) void dl_set_list(unsigned len) {
    if (len>8192) return;
    deckManager._lfList.resize(1);
    auto& list=deckManager._lfList.front();
    list.hash=1;
    list.content.clear();
    for(unsigned i=0;i<len;i++) if(work[2*i+1]<=3)
        list.content[work[2*i]]=static_cast<int>(work[2*i+1]);
    builder.filterList=&list;
}
API(dl_load) unsigned dl_load(unsigned count) {
    if(count>MAX_CARDS) return ~0u;
    return DeckManager::LoadDeck(deck,work,count,0);
}
API(dl_check) unsigned dl_check(){
    return deckManager.CheckDeck(deck,1,5);
}
API(dl_read) unsigned dl_read(unsigned len) {
    if(len>sizeof(work)) return ~0u;
    std::istringstream text(std::string(reinterpret_cast<char*>(work),len));
    auto error=DeckManager::LoadDeckFromStream(deck,text);
    write_deck();
    return error;
}
API(dl_write) unsigned dl_write() {
    std::stringstream text;
    DeckManager::SaveDeck(deck,text);
    const auto s=text.str();
    if(s.size()>sizeof(work)) return 0;
    std::memcpy(work,s.data(),s.size());
    return s.size();
}
API(dl_sort) void dl_sort(unsigned by) {
    const auto cmp = by==1 ? DataManager::deck_sort_atk : by==2 ? DataManager::deck_sort_def :
                     by==3 ? DataManager::deck_sort_id : DataManager::deck_sort_lv;
    std::sort(deck.main.begin(),deck.main.end(),cmp);
    std::sort(deck.extra.begin(),deck.extra.end(),cmp);
    write_deck();
}
API(dl_edit) unsigned dl_edit(unsigned code,int delta,int at) {
    const auto* card=find_card(code);
    if(!card) return 1;
    bool extra=(card->type & TYPES_EXTRA_DECK)!=0;
    auto& list=extra?deck.extra:deck.main;
    if(delta>0) {
        if(!builder.check_limit(card)) return 2;
        if(!(extra?builder.push_extra(card,at):builder.push_main(card,at))) return 3;
    } else {
        if(at<0) for(int i=static_cast<int>(list.size())-1;i>=0;--i)
            if(list[i]->code==code){at=i; break;}
        if(at<0 || static_cast<size_t>(at)>=list.size() || list[at]->code!=code) return 4;
        if(extra) builder.pop_extra(at); else builder.pop_main(at);
    }
    write_deck();
    return 0;
}
API(dl_move) unsigned dl_move(unsigned code,int from,int to){
    const auto* c=find_card(code);
    if(!c) return 1;
    auto& v=(c->type & TYPES_EXTRA_DECK)?deck.extra:deck.main;
    if(from<0 || to<0 || static_cast<size_t>(from)>=v.size() || static_cast<size_t>(to)>=v.size() || v[from]->code!=code) return 4;
    if(from<to) std::rotate(v.begin()+from,v.begin()+from+1,v.begin()+to+1);
    if(to<from) std::rotate(v.begin()+to,v.begin()+from,v.begin()+from+1);
    write_deck();
    return 0;
}
#endif

