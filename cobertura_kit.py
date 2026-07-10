# cobertura_kit.py — receitas de cobertura destiladas do projeto "Planta Assembly Claude"
#
# Uso (via fusion_execute): injetar este ficheiro no script e depois chamar, p.ex.:
#
#   frame = AguaFrame.from_face(ui.activeSelections.item(0).entity)
#   grupo = novo_grupo("Canil WC")
#   add_bodies(grupo, "La de Rocha Canil WC",  la_de_rocha(frame))
#   add_bodies(grupo, "Tela Vapor Canil WC",   tela_vapor(frame, offset=12.0))
#   add_bodies(grupo, "SubTelha Canil WC",     subtelha(frame, offset=12.1))
#   add_bodies(grupo, "Ripado PVC Canil WC",   ripado(frame, offset=17.5))
#   master = telha_master()
#   add_bodies(grupo, "Telhas Canil WC",       telhas(frame, master, offset=19.5))
#
# Convenções da casa (memoria da sessao 2026-07-09):
# - unidades em cm (API Fusion)
# - documento em modo DIRETO (sem timeline) — add_bodies usa bRepBodies.add sem BaseFeature
#   quando parametrico, embrulha num BaseFeature automaticamente
# - componentes novos vao para design.activeComponent (o utilizador ativa o radio button)
# - tudo o que e gerado e cortado pelo prisma da face selecionada (+ muros opcionais)

import math
import adsk.core, adsk.fusion

_app = adsk.core.Application.get()


def _design():
    return adsk.fusion.Design.cast(_app.activeProduct)


def _tbm():
    return adsk.fusion.TemporaryBRepManager.get()


def _v(x, y, z):
    return adsk.core.Vector3D.create(x, y, z)


def _p(x, y, z):
    return adsk.core.Point3D.create(x, y, z)


class AguaFrame:
    """Referencial de uma agua (plano inclinado), derivado da face selecionada.

    Eixos (mundo):
      n  — normal da face, a apontar para cima
      d  — ladeira abaixo, no plano da agua
      w  — horizontal, ao longo das fiadas (d x n)
    Coordenadas locais: (wc, sc) com origem no ponto de topo, sc cresce ladeira abaixo.
    """

    @classmethod
    def from_face(cls, face):
        return cls(face)

    def __init__(self, face):
        g = face.geometry  # proxies devolvem coordenadas de mundo
        n = g.normal.copy()
        if n.z < 0:
            n.scaleBy(-1.0)
        n.normalize()
        # ladeira abaixo = projecao de (0,0,-1) no plano
        d = _v(n.x * n.z, n.y * n.z, n.z * n.z - 1.0)
        if d.length < 1e-9:
            raise ValueError("face horizontal — usa grelhas planas, nao AguaFrame")
        d.normalize()
        w = d.crossProduct(n)
        w.normalize()
        self.n, self.d, self.w = n, d, w
        self.ang = math.acos(max(-1.0, min(1.0, n.z)))  # inclinacao da agua

        # limites em (w, s) a partir dos vertices da face
        pts = [vx.geometry for vx in face.vertices]
        topo = max(pts, key=lambda P: P.z)
        self.topo = topo
        ws, ss = [], []
        for P in pts:
            rel = topo.vectorTo(P)
            ws.append(rel.dotProduct(w))
            ss.append(rel.dotProduct(d))
        self.w0, self.w1 = min(ws), max(ws)
        self.Ltot = max(ss)

        # prisma de corte (feature temporaria: extrude simetrico da face nativa)
        self._temps = self._prisma(face)
        self.extras = []  # meios-espacos adicionais (muros)

    def _prisma(self, face):
        des = _design()
        nat = face.nativeObject if face.assemblyContext else face
        comp = nat.body.parentComponent
        tf = face.assemblyContext.transform2 if face.assemblyContext else None
        exts = comp.features.extrudeFeatures
        einp = exts.createInput(nat, adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
        einp.setSymmetricExtent(adsk.core.ValueInput.createByString("800 mm"), True)
        feat = exts.add(einp)
        temps = []
        for j in range(feat.bodies.count):
            t = _tbm().copy(feat.bodies.item(j))
            if tf:
                _tbm().transform(t, tf)
            temps.append(t)
        feat.deleteMe()
        return temps

    def muro(self, ponto_xy, direcao_xy, lado_normal_xy, alcance=800.0):
        """Restringe a zona ao meio-espaco do lado indicado de um muro vertical.
        ponto_xy=(x,y) na face do muro; direcao_xy ao longo do muro; lado_normal_xy aponta
        para o lado que FICA (p.ex. oeste do muro)."""
        wd = _v(direcao_xy[0], direcao_xy[1], 0); wd.normalize()
        nw = _v(lado_normal_xy[0], lado_normal_xy[1], 0); nw.normalize()
        centro = _p(ponto_xy[0] + nw.x * alcance / 2,
                    ponto_xy[1] + nw.y * alcance / 2, 300.0)
        obb = adsk.core.OrientedBoundingBox3D.create(centro, wd, nw, 2000.0, alcance, 900.0)
        self.extras.append(_tbm().createBox(obb))

    def ponto(self, wc, sc, off=0.0):
        """ponto na agua: origem + w*wc + d*sc + n*off"""
        P = self.topo.copy()
        for vec, esc in ((self.w, wc), (self.d, sc), (self.n, off)):
            vv = vec.copy(); vv.scaleBy(esc)
            P.translateBy(vv)
        return P

    def clip(self, body):
        """intersecta com os extras (muros) e depois com o prisma da zona; None se vazio"""
        piece = body
        for ex in self.extras:
            piece2 = _tbm().copy(piece)
            try:
                _tbm().booleanOperation(piece2, _tbm().copy(ex),
                                        adsk.fusion.BooleanTypes.IntersectionBooleanType)
            except Exception:
                return None
            if piece2.vertices.count == 0:
                return None
            piece = piece2
        for tp in self._temps:
            p2 = _tbm().copy(piece)
            try:
                _tbm().booleanOperation(p2, _tbm().copy(tp),
                                        adsk.fusion.BooleanTypes.IntersectionBooleanType)
                if p2.vertices.count > 0:
                    return p2
            except Exception:
                pass
        return None

    def caixa(self, wc_centro, sc_inicio, W, SL, off, TH):
        """caixa deitada na agua: centro em w, começa em sc_inicio, SL ladeira abaixo,
        espessura TH a partir de off (medida na normal)"""
        centro = self.ponto(wc_centro, sc_inicio + SL / 2.0, off + TH / 2.0)
        obb = adsk.core.OrientedBoundingBox3D.create(centro, self.w, self.d, W, SL, TH)
        return _tbm().createBox(obb)


# ---------------------------------------------------------------- materiais

def la_de_rocha(frame, placa=(60.0, 120.0, 12.0), offset=0.0):
    """placas deitadas: placa=(largura_w, comprimento_s, espessura)"""
    W, SL0, TH = placa
    out = []
    sv = 0.0
    while sv < frame.Ltot:
        SL = min(SL0, frame.Ltot - sv)
        wc = frame.w0
        while wc < frame.w1:
            Wc = min(W, frame.w1 - wc)
            b = frame.clip(frame.caixa(wc + Wc / 2, sv, Wc, SL, offset, TH))
            if b:
                out.append(b)
            wc += W
        sv += SL0
    return out


def tela_vapor(frame, largura=150.0, espessura=0.1, offset=0.0, gap=0.5):
    out = []
    sv = 0.0
    while sv < frame.Ltot:
        SL = min(largura, frame.Ltot - sv)
        b = frame.clip(frame.caixa((frame.w0 + frame.w1) / 2, sv,
                                   frame.w1 - frame.w0, SL - gap, offset, espessura))
        if b:
            out.append(b)
        sv += largura
    return out


def lambrim(frame, prancha=(200.0, 12.0, 2.1), passo_fiada=12.1,
            desencontro=100.0, gap=0.5, offset=0.0):
    """pranchas ao longo de w, fiadas a subir a ladeira, juntas desencontradas em grelha fixa"""
    PL, PW, PT = prancha
    out = []
    i = 0
    while (i + 0.5) * passo_fiada < frame.Ltot:
        sv = frame.Ltot - (i + 1) * passo_fiada  # a preencher de baixo para cima visualmente e igual
        sc = i * passo_fiada
        base = frame.w0 if i % 2 == 0 else frame.w0 - desencontro
        k0 = int(math.floor((frame.w0 - base) / PL))
        wc = base + k0 * PL
        while wc < frame.w1:
            pa, pb = max(wc, frame.w0), min(wc + PL, frame.w1)
            L = (pb - pa) - gap
            if L >= 5:
                b = frame.clip(frame.caixa((pa + pb) / 2, sc, L, PW, offset, PT))
                if b:
                    out.append(b)
            wc += PL
        i += 1
    return out


def osb(frame, placa=(67.5, 250.0, 1.8), desencontro=None, gap=0.5, offset=0.0):
    """placas verticais (comprimento na pendente), filas com desencontro horizontal"""
    PW, PL, PT = placa
    if desencontro is None:
        desencontro = PW / 2
    out = []
    r = 0
    while r * PL < frame.Ltot:
        sv = r * PL
        SL = min(PL, frame.Ltot - sv)
        woff = 0.0 if r % 2 == 0 else -desencontro
        wc = frame.w0 + woff
        while wc < frame.w1:
            b = frame.clip(frame.caixa(wc + PW / 2, sv, PW - gap, SL - gap, offset, PT))
            if b:
                out.append(b)
            wc += PW
        r += 1
    return out


def subtelha(frame, chapa=(96.0, 200.0), onda=(5.0, 10.0), espessura=0.4,
             sobreposicao=10.0, offset=0.0):
    """chapas onduladas (onda triangular): ondas ao longo de w, comprimento na pendente"""
    SW, SL0 = chapa
    WH, WP = onda
    TH = espessura
    nseg = int(SW / (WP / 2)) - 1  # segmentos de meia-onda

    def make_sheet(w_ini, sv, SL):
        body = None
        for k in range(nseg):
            wa = k * (WP / 2)
            za = 0.0 if k % 2 == 0 else WH
            zb = WH if k % 2 == 0 else 0.0
            cw = (za + zb) / 2 + TH / 2
            centro = frame.ponto(w_ini + wa + WP / 4, sv + SL / 2, offset + cw)
            dw = frame.w.copy(); dw.scaleBy(WP / 2)
            dn = frame.n.copy(); dn.scaleBy(WH if k % 2 == 0 else -WH)
            dseg = _v(dw.x + dn.x, dw.y + dn.y, dw.z + dn.z)
            dseg.normalize()
            obb = adsk.core.OrientedBoundingBox3D.create(
                centro, dseg, frame.d, math.hypot(WP / 2, WH) + 0.5, SL, TH)
            pl = _tbm().createBox(obb)
            if body is None:
                body = pl
            else:
                _tbm().booleanOperation(body, pl, adsk.fusion.BooleanTypes.UnionBooleanType)
        return body

    out = []
    sv = 0.0
    while sv < frame.Ltot:
        SL = min(SL0, frame.Ltot - sv)
        wc = frame.w0
        while wc < frame.w1:
            b = frame.clip(make_sheet(wc, sv, SL))
            if b:
                out.append(b)
            wc += SW
        sv += SL0 - sobreposicao
    return out


def ripado(frame, ripa=(3.0, 200.0, 2.0), passo=35.0, gap=0.5, offset=0.0):
    """ripas horizontais (ao longo de w) a cada `passo` na pendente"""
    RW, RL, RT = ripa
    out = []
    svs = [RW / 2 + passo * k for k in range(int((frame.Ltot - RW) // passo) + 1)]
    if frame.Ltot - RW / 2 - svs[-1] > 10:
        svs.append(frame.Ltot - RW / 2)
    for sv in svs:
        wc = frame.w0
        while wc < frame.w1:
            L = min(RL, frame.w1 - wc) - gap
            if L >= 5:
                b = frame.clip(frame.caixa(wc + (L + gap) / 2, sv - RW / 2, L, RW, offset, RT))
                if b:
                    out.append(b)
            wc += RL
        # nota: sv e o centro da ripa na pendente; caixa() recebe inicio
    return out


def telha_lusa_master(L=44.2, Wt=26.2, T=1.2, Rout=5.5, Rin=4.3):
    """constroi a Telha Lusa simplificada na origem (deitada em XY, canudo no lado +x):
    aba plana (Wt - 2*Rout) + meia cana em casca. Igual ao doc Part 'Telha Lusa 442x262'."""
    tbm = _tbm()
    Wp = Wt - 2 * Rout
    telha = tbm.createBox(adsk.core.OrientedBoundingBox3D.create(
        _p(Wp / 2, L / 2, T / 2), _v(1, 0, 0), _v(0, 1, 0), Wp, L, T))
    cx = Wp + Rout
    outer = tbm.createCylinderOrCone(_p(cx, 0, 0), Rout, _p(cx, L, 0), Rout)
    inner = tbm.createCylinderOrCone(_p(cx, -1, 0), Rin, _p(cx, L + 1, 0), Rin)
    tbm.booleanOperation(outer, inner, adsk.fusion.BooleanTypes.DifferenceBooleanType)
    corte = tbm.createBox(adsk.core.OrientedBoundingBox3D.create(
        _p(cx, L / 2, -10), _v(1, 0, 0), _v(0, 1, 0), 30, L + 4, 20))
    tbm.booleanOperation(outer, corte, adsk.fusion.BooleanTypes.DifferenceBooleanType)
    tbm.booleanOperation(telha, outer, adsk.fusion.BooleanTypes.UnionBooleanType)
    return telha


def telha_master(nome="Telha Lusa"):
    """corpo-mestre da telha: procura nos documentos abertos; se nao existir, constroi
    a partir dos parametros (telha_lusa_master) — sem dependencias externas."""
    for d in _app.documents:
        dd = adsk.fusion.Design.cast(d.products.itemByProductType('DesignProductType'))
        if dd:
            for b in dd.rootComponent.bRepBodies:
                if b.name == nome:
                    return _tbm().copy(b)
    return telha_lusa_master()


def telhas(frame, master, telha=(26.2, 44.2, 1.2), passo=(35.0, 22.0),
           offset=0.0, beirado=True, canudo_no_fim_w1=False, ancora_w=None):
    """telha lusa: master na origem (aba em x 0..w_aba, canudo x ate telha[0], comprimento y).
    passo=(pendente, horizontal). Inclinacao de assentamento automatica (pe ergue espessura).
    canudo_no_fim_w1: usa o frame invertido para o canudo calhar do lado w1 (p.ex. contra muro).
    ancora_w: coordenada w onde encosta a 1a coluna (default w1)."""
    TW, TL, TT = telha
    passo_s, passo_w = passo
    dl = math.asin(TT / TL)
    ae = frame.ang - dl
    zup = _v(0, 0, 1)

    # ladeira abaixo horizontal
    h = _v(frame.d.x, frame.d.y, 0.0)
    h.normalize()

    if canudo_no_fim_w1:
        # base no pe, Y ladeira ACIMA
        Yl = _v(-h.x * math.cos(ae), -h.y * math.cos(ae), math.sin(ae))
    else:
        # base na cabeca, Y ladeira abaixo
        Yl = _v(h.x * math.cos(ae), h.y * math.cos(ae), -math.sin(ae))
    Xl = Yl.crossProduct(zup)
    Xl.normalize()
    Zl = Xl.crossProduct(Yl)

    if ancora_w is None:
        ancora_w = frame.w1
    out = []
    nrows = int(math.ceil((frame.Ltot - TL) / passo_s)) + (2 if beirado else 1)
    for r in range(nrows):
        s_head = r * passo_s if not canudo_no_fim_w1 else frame.Ltot - r * passo_s
        if canudo_no_fim_w1:
            base_s = s_head  # pe da telha
            basePt = frame.ponto(0, base_s, offset)
            basePt.translateBy(_v(0, 0, TT))  # pe erguido
        else:
            basePt = frame.ponto(0, s_head, offset)
        k = 0
        while True:
            wc = ancora_w - TW - k * passo_w
            if wc + TW < frame.w0 - 1:
                break
            m = adsk.core.Matrix3D.create()
            org = frame.ponto(wc if Xl.dotProduct(frame.w) > 0 else wc + TW, 0, 0)
            # origem: reposiciona so em w; s/off vem de basePt
            org = basePt.copy()
            desloc = frame.w.copy(); desloc.scaleBy(wc if Xl.dotProduct(frame.w) > 0 else wc + TW)
            org.translateBy(desloc)
            m.setWithCoordinateSystem(org, Xl, Yl, Zl)
            cp = _tbm().copy(master)
            _tbm().transform(cp, m)
            b = frame.clip(cp)
            if b:
                out.append(b)
            k += 1
    return out


def vigas(frame, viga=(8.0, 12.0, 450.0), passo=125.0, offset=0.0, gap=0.5):
    """vigas ao longo de w, linhas a cada `passo` na pendente + bordos"""
    BW, BH, BL = viga
    out = []
    svs = [0.0] + [passo * k - BW / 2 for k in range(1, int(frame.Ltot // passo) + 1)] \
          + [frame.Ltot - BW]
    for sv in svs:
        wc = frame.w0
        while wc < frame.w1:
            L = min(BL, frame.w1 - wc) - gap
            if L >= 5:
                b = frame.clip(frame.caixa(wc + (L + gap) / 2, sv, L, BW, offset, BH))
                if b:
                    out.append(b)
            wc += BL
        # sem clip nos topos se preferires: troca frame.clip por identidade
    return out


# ---------------------------------------------------------------- componentes

def novo_grupo(nome):
    """componente novo dentro do componente ativo (convencao: radio button do utilizador)"""
    alvo = _design().activeComponent
    occ = alvo.occurrences.addNewComponent(adsk.core.Matrix3D.create())
    occ.component.name = nome
    return occ.component


def add_bodies(parent_comp, nome, bodies):
    occ = parent_comp.occurrences.addNewComponent(adsk.core.Matrix3D.create())
    comp = occ.component
    comp.name = nome
    des = _design()
    if des.designType == adsk.fusion.DesignTypes.ParametricDesignType:
        bf = comp.features.baseFeatures.add()
        bf.startEdit()
        try:
            for b in bodies:
                comp.bRepBodies.add(b, bf)
        finally:
            bf.finishEdit()
    else:
        for b in bodies:
            comp.bRepBodies.add(b)
    print(f"{nome} -> {comp.bRepBodies.count} corpos")
    return comp


# ---------------------------------------------------------------- exportar

def exportar_json(caminho, incluir_stats=True, ignorar=(), apenas=None,
                  expandir_corpos=(), so_visiveis=False):
    """Exporta a arvore de componentes (como no browser do Fusion) para JSON.

    caminho          — ficheiro .json de destino
    incluir_stats    — contagens (inteiras/cortadas/equivalentes) nas folhas com corpos
    ignorar          — nomes de componentes a podar (a subarvore inteira sai do export)
    apenas           — se dado, whitelist do 1o nivel: so estas assemblies entram
    expandir_corpos  — nomes de componentes cujos corpos (BRep e mesh) sao listados
                       um a um como items (para assemblies de objetos importados)
    so_visiveis      — salta occurrences com a lampada desligada (guias escondidos)
    """
    import json

    def area_corpo(b):
        # area util de uma peca:
        #  - pecas simples (caixas, telhas): a maior face (o "plano" da placa)
        #  - pecas complexas (onduladas, unioes): metade da superficie total
        #    (~area desenvolvida do material)
        if b.faces.count > 10:
            return b.area / 2.0
        return max((f.area for f in b.faces), default=0.0)

    def stats(comp):
        vols = [b.volume for b in comp.bRepBodies]
        ref = max(vols)
        inteiras = sum(1 for v in vols if v >= 0.985 * ref)
        area = sum(area_corpo(b) for b in comp.bRepBodies) / 10000.0  # cm2 -> m2
        return {
            "pecas": len(vols),
            "inteiras": inteiras,
            "cortadas": len(vols) - inteiras,
            "area_m2": round(area, 2),
        }

    def corpos_como_items(comp):
        items = []
        for b in comp.bRepBodies:
            items.append({"nome": b.name, "tipo": "solido",
                          "area_m2": round(area_corpo(b) / 10000.0, 2)})
        for m in comp.meshBodies:
            items.append({"nome": m.name, "tipo": "mesh"})
        return items

    def no(occ):
        comp = occ.component
        if comp.name in ignorar:
            return None
        if so_visiveis and not occ.isLightBulbOn:
            return None
        node = {"nome": comp.name}
        if comp.name in expandir_corpos:
            node["items"] = corpos_como_items(comp)
            return node
        if comp.bRepBodies.count and incluir_stats:
            node.update(stats(comp))
        if comp.meshBodies.count:
            node["corpos_mesh"] = comp.meshBodies.count
        filhos = [no(k) for k in occ.childOccurrences]
        filhos = [f for f in filhos if f]
        if filhos:
            node["items"] = filhos
        return node

    root = _design().rootComponent
    arvore = {"nome": root.name}
    tops = []
    for o in root.occurrences:
        if apenas is not None and o.component.name not in apenas:
            continue
        n = no(o)
        if n:
            tops.append(n)
    arvore["items"] = tops

    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(arvore, f, ensure_ascii=False, indent=2)
    print(f"exportado: {caminho}")
    return arvore


def exportar_componentes_json(caminho, projeto=None, ignorar=(), so_visiveis=False,
                              materiais=None, notas=None):
    """Export plano no schema "componentes-v1".

    {
      "schema": "componentes-v1", "projeto": ..., "data": "YYYY-MM-DD",
      "origem": "Fusion MCP",
      "componentes": [
        {"nome", "quantidade", "unidade": "un", "grupo": "A/B",
         "cortadas", "area_m2", "dimensoes": {comprimento_mm, largura_mm, altura_mm},
         "material", "notas"}
      ]
    }

    Campos sem valor fiavel ficam ausentes (nunca "" nem 0).
    materiais / notas: dicionarios opcionais {substring do nome: valor}.
    """
    import json, datetime

    def lookup(dic, nome):
        if not dic:
            return None
        for k, v in dic.items():
            if k in nome:
                return v
        return None

    def dimensoes_ref(comp):
        # peca de referencia = maior corpo; so para pecas simples (<=10 faces)
        ref = max(comp.bRepBodies, key=lambda b: b.volume)
        if ref.faces.count > 10:
            return None, ref
        face = max(ref.faces, key=lambda f: f.area)
        try:
            pr = face.evaluator.parametricRange()
            du = abs(pr.maxPoint.x - pr.minPoint.x)
            dv = abs(pr.maxPoint.y - pr.minPoint.y)
        except Exception:
            return None, ref
        esp = ref.volume / face.area
        comp_mm = round(max(du, dv) * 10, 1)
        larg_mm = round(min(du, dv) * 10, 1)
        alt_mm = round(esp * 10, 1)
        return {"comprimento_mm": comp_mm, "largura_mm": larg_mm,
                "altura_mm": alt_mm}, ref

    def area_m2(comp):
        tot = 0.0
        for b in comp.bRepBodies:
            if b.faces.count > 10:
                tot += b.area / 2.0
            else:
                tot += max((f.area for f in b.faces), default=0.0)
        return round(tot / 10000.0, 2)

    def item_de(comp):
        vols = [b.volume for b in comp.bRepBodies]
        refv = max(vols)
        cortadas = sum(1 for v in vols if v < 0.985 * refv)
        item = {"nome": comp.name, "quantidade": len(vols), "unidade": "un"}
        if cortadas:
            item["cortadas"] = cortadas
        item["area_m2"] = area_m2(comp)
        dims, _ = dimensoes_ref(comp)
        if dims:
            item["dimensoes"] = dims
        mat = lookup(materiais, comp.name)
        if mat:
            item["material"] = mat
        nt = lookup(notas, comp.name)
        if nt:
            item["notas"] = nt
        return item

    def seccao(occ):
        """devolve (componente_folha, assembly) — um deles None"""
        comp = occ.component
        if comp.name in ignorar:
            return None, None
        if so_visiveis and not occ.isLightBulbOn:
            return None, None
        filhos_comp = []
        filhos_asm = []
        for k in occ.childOccurrences:
            fc, fa = seccao(k)
            if fc:
                filhos_comp.append(fc)
            if fa:
                filhos_asm.append(fa)
        itens_proprios = []
        if comp.bRepBodies.count:
            itens_proprios.append(item_de(comp))
        if comp.meshBodies.count:
            itens_proprios.append({"nome": comp.name, "quantidade": comp.meshBodies.count,
                                   "unidade": "un", "notas": "corpos mesh importados"})
        if filhos_comp or filhos_asm:
            # e uma assembly (seccao)
            asm = {"nome": comp.name, "componentes": itens_proprios + filhos_comp}
            if filhos_asm:
                asm["assemblies"] = filhos_asm
            return None, asm
        if len(itens_proprios) == 1:
            return itens_proprios[0], None
        if itens_proprios:
            return None, {"nome": comp.name, "componentes": itens_proprios}
        return None, None

    root = _design().rootComponent
    top_comp, top_asm = [], []
    for o in root.occurrences:
        fc, fa = seccao(o)
        if fc:
            top_comp.append(fc)
        if fa:
            top_asm.append(fa)

    doc = {
        "schema": "componentes-v1",
        "projeto": projeto or root.name,
        "data": datetime.date.today().isoformat(),
        "origem": "Fusion MCP",
        "assemblies": top_asm,
        "componentes": top_comp,
    }
    def contar(d):
        n = len(d.get("componentes", []))
        for a in d.get("assemblies", []):
            n += contar(a)
        return n

    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
    print(f"exportado: {caminho} ({contar(doc)} componentes)")
    return doc


# ---------------------------------------------------------------- inventario

def inventario(keywords=("Lambrim", "OSB", "Rocha", "Vigas", "Tela", "SubTelha",
                         "Ripado", "Telhas")):
    """conta pecas por componente: inteiras vs cortadas + equivalentes (ref = maior corpo)"""
    root = _design().rootComponent
    vistos = set()
    linhas = []
    for o in root.allOccurrences:
        c = o.component
        if c.name in vistos or c.bRepBodies.count == 0:
            continue
        if not any(k in c.name for k in keywords):
            continue
        vistos.add(c.name)
        vols = [b.volume for b in c.bRepBodies]
        ref = max(vols)
        inteiras = sum(1 for v in vols if v >= 0.985 * ref)
        total = sum(vols)
        linhas.append((c.name, len(vols), inteiras, len(vols) - inteiras,
                       round(total), round(total / ref, 2)))
    print(f"{'componente':40s} {'pecas':>6s} {'inteir':>6s} {'cortad':>6s} {'vol cm3':>10s} {'equiv':>7s}")
    for ln in linhas:
        print(f"{ln[0]:40s} {ln[1]:6d} {ln[2]:6d} {ln[3]:6d} {ln[4]:10d} {ln[5]:7.2f}")
    return linhas
