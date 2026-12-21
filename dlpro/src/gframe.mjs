// One narrow binding to the modified YGOPro DeckManager, DeckBuilder and DataManager.
// The reactor is compiled once, takes no filesystem or network capabilities.
export async function loadGFrame(cards,bytes){
  let y
  const wasi={
    proc_exit(n){throw Error('YGOPro · 操作中断 '+n)},
    fd_prestat_get(){return 8},fd_prestat_dir_name(){return 8},fd_close(){return 8},fd_seek(){return 8},fd_write(){return 8},fd_read(){return 8},
    fd_fdstat_get(){return 8},environ_get(){return 0},environ_sizes_get(){return 0},
    clock_time_get(){return 52},random_get(p,n){crypto.getRandomValues(new Uint8Array(y.memory.buffer,p,n));return 0}
  }
  const result=await WebAssembly.instantiate(bytes,{wasi_snapshot_preview1:wasi})
  y=result.instance.exports
  y._initialize()
  const buf=y.dl_buffer(), work=()=>new Uint32Array(y.memory.buffer,buf,16384)
  const bytesInMem=()=>new Uint8Array(y.memory.buffer,buf,65536)
  for(const c of Object.values(cards))if(c.cid&&c.ok&&!c.hide)y.dl_register(c.id,c.alias,c.type,c.lv&255,c.atk,c.def)
  function load(d){
    if(d.main.length+d.ex.length>1000)throw Error('卡组张数过多')
    const buffer=work()
    buffer.set(d.main);buffer.set(d.ex,d.main.length)
    let err=y.dl_load(d.main.length+d.ex.length)
    if(err)throw Error('YGOPro 卡池未收录 '+(err>>>0))
  }
  function read(){
    const b=work(),e=2+b[0]
    return {main:[...b.slice(2,e)],ex:[...b.slice(e,e+b[1])]}
  }
  function setList(list){
    const values=[...new Map(list).entries()].flat()
    if(values.length>16384)throw Error('限制表过长')
    work().set(values)
    y.dl_set_list(values.length/2)
  }
  function edit(d,code,delta,at=-1){
    load(d)
    const err=y.dl_edit(code,delta,at)
    if(err)return ['','卡片不可用','同名卡最多三张','卡组已满','未找到对应卡片'][err]||'编辑失败'
    Object.assign(d,read());return ''
  }
  function move(d,code,from,to){
    load(d)
    if(!y.dl_move(code,from,to)) Object.assign(d,read())
  }
  function sort(d,mode=0){
    load(d);y.dl_sort(mode);Object.assign(d,read())
  }
  function check(d){
    load(d)
    const res=y.dl_check()>>>0
    return {status:res>>>28,detail:res&0x0fffffff}
  }
  function ydk(d){
    load(d)
    const len=y.dl_write()
    return new TextDecoder().decode(bytesInMem().subarray(0,len))
  }
  function parse(text){
    const arr=new TextEncoder().encode(text)
    if(arr.length>65536) throw Error('YDK 文件超过 64 KiB')
    bytesInMem().set(arr)
    const err=y.dl_read(arr.length)
    if(err)throw Error('YGOPro 卡池未收录 '+(err>>>0))
    return read()
  }
  return {setList,check,edit,move,sort,ydk,parse}
}

