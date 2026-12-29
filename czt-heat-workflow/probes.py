"""以同一份 2024 年数据分别走数值验收和关联检查。每次只改变位置信息。"""
import json

def experiment(engine,out,read,save,run,index,align):
    data=read(engine/"格网属性.csv")
    coords=index(data)
    fields=["grid_id","row","col",*[x+"2024" for x in ("LST","POP","BU","CR","FO","GR","WA")]]
    original=[{k:r[k] for k in fields} for r in data]
    tests=[]
    for i,title in enumerate(["未改动","互换前两格编号","首格行号偏移","首格列号偏移","前两格位置重合"]):
        rows=[r.copy() for r in original]
        a,b=rows[:2]
        if i==1: a["grid_id"],b["grid_id"]=b["grid_id"],a["grid_id"]
        if i==2: a["row"]=str(int(a["row"])+1)
        if i==3: a["col"]=str(int(a["col"])-1)
        if i==4: a["row"],a["col"]=b["row"],b["col"]
        file=out/f"test{i}.csv"
        save(file,rows)
        dest=out/f"case{i}"
        run(engine/"scripts/run_analysis.py","--year",2024,"--input",file,"--output",dest)
        status=json.loads((dest/"run_log.json").read_text(encoding="utf-8-sig"))["acceptance"]
        try:
            align(rows,coords)
            result="通过"
        except ValueError as e:
            result=str(e)
        tests.append(dict(case=title,numeric_check=status,location_check=result))
    save(out/"位置检查试验.csv",tests)
    print(tests)

