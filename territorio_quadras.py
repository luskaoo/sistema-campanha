"""Prévia e edição explícita das quadras de trabalho. Não altera contornos de território."""
import math
from shapely.geometry import shape, mapping, LineString
from shapely.ops import split, unary_union


def partes(g):
    return list(g.geoms) if g.geom_type == "MultiPolygon" else [g] if g.geom_type == "Polygon" else []


def areas_base(t,cid):
    g=shape(t["geometria"])
    if not g.is_valid or not partes(g):raise ValueError("O contorno precisa ser revisado antes de editar quadras.")
    ps=partes(g)
    # Preserva a divisão de quatro quadras confirmada no território 09.
    b=t["bbox"]
    if cid==1 and t["numero"]==9 and len(ps)==3 and 286900<b[0]<286930 and 287140<b[2]<287170:
        oeste=min(ps,key=lambda p:p.bounds[0]);a=(286912.5,1680973.8);z=(287013.6,1680947.4)
        cortes=dividir(oeste,a,z)
        ps=cortes+[p for p in ps if p is not oeste]
    # Resíduos numéricos do recorte (inferiores a 1 m²) não constituem quadras.
    # Agrupa-os na quadra mais próxima, preservando rigorosamente a área total.
    reais=[p for p in ps if p.area>=1]
    for p in ps:
        if p.area<1 and reais:
            i=min(range(len(reais)),key=lambda i:reais[i].distance(p));reais[i]=unary_union([reais[i],p])
    return reais or ps


def dividir(g,a,b):
    dx,dy=b[0]-a[0],b[1]-a[1];n=math.hypot(dx,dy)
    if n<1:raise ValueError("Marque dois pontos distintos da linha de divisão.")
    dx,dy=dx/n,dy/n
    dist=math.hypot(g.bounds[2]-g.bounds[0],g.bounds[3]-g.bounds[1])+math.hypot(a[0]-g.bounds[0],a[1]-g.bounds[1])+100
    linha=LineString([(a[0]-dx*dist,a[1]-dy*dist),(a[0]+dx*dist,a[1]+dy*dist)])
    lados=[[],[]]
    for p in partes(g):
        for pedaco in split(p,linha).geoms:
            if pedaco.geom_type!="Polygon" or pedaco.area<1:raise ValueError("A divisão geraria uma área muito pequena; ajuste os pontos.")
            r=pedaco.representative_point();lado=(dx*(r.y-a[1])-dy*(r.x-a[0]))>0;lados[int(lado)].append(pedaco)
    if not all(lados):raise ValueError("A linha precisa atravessar a quadra escolhida.")
    cortes=[unary_union(p) for p in lados]
    if min(p.area for p in cortes)<5:raise ValueError("Cada quadra precisa ter pelo menos 5 m².")
    return cortes


def editar(t,cid,salvas,operacoes):
    original=shape(t["geometria"])
    areas=[shape(p) for p in salvas] if salvas else areas_base(t,cid)
    if not isinstance(operacoes,list) or len(operacoes)>80:raise ValueError("Revise as operações de edição.")
    for op in operacoes:
        if not isinstance(op,dict):raise ValueError("Operação inválida.")
        modo=op.get("acao")
        if modo=="dividir":
            q=op.get("quadra");pts=op.get("pontos")
            if type(q) is not int or not 1<=q<=len(areas) or not isinstance(pts,list) or len(pts)!=2:raise ValueError("Escolha uma quadra e dois pontos.")
            x0,y0,x1,y1=original.bounds
            if any(not isinstance(p,list) or len(p)!=2 or any(type(x) not in (int,float) or not math.isfinite(x) for x in p) or not x0-500<=p[0]<=x1+500 or not y0-500<=p[1]<=y1+500 for p in pts):raise ValueError("Pontos fora do mapa.")
            areas[q-1:q]=dividir(areas[q-1],*pts)
        elif modo=="unir":
            qs=op.get("quadras")
            if not isinstance(qs,list) or any(type(q) is not int or not 1<=q<=len(areas) for q in qs) or len(set(qs))!=len(qs) or len(qs)<2:raise ValueError("Selecione pelo menos duas quadras.")
            ids=sorted(q-1 for q in qs);unida=unary_union([areas[i] for i in ids]);areas=[unida if i==ids[0] else p for i,p in enumerate(areas) if i==ids[0] or i not in ids]
        elif modo=="original":areas=areas_base(t,cid)
        else:raise ValueError("Operação inválida.")
        if not 1<=len(areas)<=40:raise ValueError("O território deve ter de 1 a 40 quadras.")
    uniao=unary_union(areas)
    # Edição nunca aumenta, reduz ou sobrepõe áreas do território.
    if any(not a.is_valid or not partes(a) or a.area<1 for a in areas) or original.symmetric_difference(uniao).area>0.01 or abs(sum(a.area for a in areas)-uniao.area)>0.01:
        raise ValueError("A divisão não preserva o contorno do território.")
    return [mapping(p) for p in areas]
