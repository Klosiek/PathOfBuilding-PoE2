"""Rewrite Path of Building's extended Lua syntax (+=, -=, ..=, const, continue, ?., |a| -> lambdas)
into plain Lua 5.1 so that a stock LuaJIT can run PoB headless. Used by pobai.py."""
import re,sys,os,shutil
KW=set("and break do else elseif end false for function goto if in local nil not or repeat return then true until while".split())
RC1=re.compile(r'--\[(=*)\[');RC2=re.compile(r'\[(=*)\[');RN=re.compile(r'[A-Za-z_][A-Za-z0-9_]*');RNUM=re.compile(r'0[xX][0-9a-fA-F]+|\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?')
def tokenize(s):
    toks=[];i=0;n=len(s);line=1
    while i<n:
        c=s[i]
        if c=='\n': line+=1;i+=1;continue
        if c in ' \t\r': i+=1;continue
        if s.startswith('--',i):
            m=RC1.match(s,i)
            if m:
                e=s.find(']'+m.group(1)+']',i); e=n if e<0 else e+len(m.group(1))+2
            else:
                e=s.find('\n',i); e=n if e<0 else e
            line+=s.count('\n',i,e); i=e; continue
        m=RC2.match(s,i)
        if m:
            e=s.find(']'+m.group(1)+']',i)+len(m.group(1))+2
            toks.append(('str',i,e,line)); line+=s.count('\n',i,e); i=e; continue
        if c in '"\'':
            j=i+1
            while s[j]!=c:
                if s[j]=='\\': j+=1
                j+=1
            toks.append(('str',i,j+1,line)); i=j+1; continue
        m=RN.match(s,i)
        if m:
            w=m.group(0); toks.append(('kw' if w in KW else 'name',i,i+len(w),line)); i+=len(w); continue
        m=RNUM.match(s,i)
        if m: toks.append(('num',i,i+len(m.group(0)),line)); i+=len(m.group(0)); continue
        for op in ('...','..','==','~=','<=','>=','::','?.'):
            if s.startswith(op,i): toks.append(('op',i,i+len(op),line)); i+=len(op); break
        else:
            toks.append(('op',i,i+1,line)); i+=1
    return toks
def txt(s,t): return s[t[1]:t[2]]
def prefix_start(s,toks,k):
    # toks[k] is last token of prefixexp; return index of first token
    while k>=0:
        t=txt(s,toks[k])
        if t in (')',']'):
            o='(' if t==')' else '['; d=0
            while True:
                tt=txt(s,toks[k])
                if tt==t: d+=1
                elif tt==o:
                    d-=1
                    if d==0: break
                k-=1
            # what precedes?
            if k-1>=0 and (toks[k-1][0] in('name','str') or txt(s,toks[k-1]) in (')',']','.',':','?.')) and not (t==')' and toks[k-1][0]=='kw'):
                k-=1; continue
            return k
        if toks[k][0] in ('name','str'):
            if k-1>=0 and txt(s,toks[k-1]) in ('.',':','?.'): k-=2; continue
            return k
        return k
    return 0

def fix_optional(s):
    toks=tokenize(s)
    idx=[i for i,t in enumerate(toks) if txt(s,t)=='?.']
    for k in reversed(idx):
        st=prefix_start(s,toks,k-1)
        a=toks[st][1]; b=toks[k-1][2]; nxt=toks[k+1]
        pre='(%s or __EMPTY)'%s[a:b]
        if txt(s,nxt) in ('[',':'): s=s[:a]+pre+s[toks[k][2]:]
        else: s=s[:a]+pre+'.'+s[toks[k][2]:]
    return s
def fix_compound(s):
    toks=tokenize(s); edits=[]
    for i,t in enumerate(toks[:-1]):
        tt=txt(s,t)
        if tt in ('+','-','*','/','..','%') and txt(s,toks[i+1])=='=' and toks[i+1][1]==t[2]:
            op=tt; st=prefix_start(s,toks,i-1)
            lhs=s[toks[st][1]:toks[i-1][2]]
            j=i+2; d=0
            while j<len(toks):
                t2=toks[j]; t2t=txt(s,t2)
                if d==0 and j>i+2 and t2[3]!=toks[j-1][3] and txt(s,toks[j-1]) not in ('+','-','*','/','..','and','or','(',',','{','='): break
                if d==0 and t2t in ('end','else','elseif',';','local','return','if','for','while','break','goto','until'): break
                if d==0 and t2[0]=='name' and j>i+2 and toks[j-1][0] in('name','num','str'): break
                if d==0 and t2t in(')',']','}'): break
                if t2t in ('(','[','{'): d+=1
                if t2t in (')',']','}'): d-=1
                j+=1
            rhs=s[toks[i+2][1]:toks[j-1][2]]
            edits.append((toks[st][1],toks[j-1][2],'%s = %s %s (%s)'%(lhs,lhs,op,rhs)))
    for a,b,r in reversed(edits): s=s[:a]+r+s[b:]
    return s
def fix_const(s):
    toks=tokenize(s)
    for t in reversed(toks):
        if t[0]=='name' and txt(s,t)=='const': s=s[:t[1]]+'local'+s[t[2]:]
    return s
def fix_continue(s):
    toks=tokenize(s)
    ci=set(i for i,t in enumerate(toks) if t[0]=='name' and txt(s,t)=='continue' and txt(s,toks[i-1]) not in ('goto','::'))
    if not ci: return s
    stack=[]; edits=[]; cnt=0; need={}
    for i,t in enumerate(toks):
        tt=txt(s,t)
        if i in ci:
            for bi in range(len(stack)-1,-1,-1):
                b=stack[bi]
                if b[0] in('for','while','repeat'):
                    if b[1] not in need: cnt+=1; need[b[1]]='continue_%d'%cnt
                    edits.append((t[1],t[2],'goto '+need[b[1]])); break
                if b[0]=='function': raise Exception('continue outside loop')
            continue
        if t[0]!='kw': continue
        if tt in('function','if','for','while','repeat'): stack.append([tt,i,False])
        elif tt=='do':
            if stack and stack[-1][0] in('for','while') and not stack[-1][2]: stack[-1][2]=True
            else: stack.append(['do',i,True])
        elif tt in('end','until'):
            b=stack.pop()
            if b[1] in need:
                if tt=='until': raise Exception('repeat continue')
                edits.append((t[1],t[1],'::%s:: '%need[b[1]]))
    for a,b,r in sorted(edits,reverse=True): s=s[:a]+r+s[b:]
    return s

NEEDS = re.compile(r'\?\.|[+\-*/%]=|\.\.=|\bconst\b|\bcontinue\b|\|[\w, ]*\|\s*->')

def fix_lambda(s):
    # single-expression lambdas: |a, b| -> expr   =>   function(a, b) return expr end
    toks = tokenize(s)
    for i in range(len(toks) - 1, -1, -1):  # last first, so that nested lambdas are rewritten inside out
        if txt(s, toks[i]) != '|':
            continue
        close = i + 1
        while close < len(toks) and (toks[close][0] == 'name' or txt(s, toks[close]) in (',', '...')):
            close += 1
        if s[toks[close][1]:toks[close][2]] != '|' or [txt(s, t) for t in toks[close + 1:close + 3]] != ['-', '>']:
            continue
        # the expression ends at a closing bracket, separator or new statement outside its own brackets
        first = j = close + 3
        depth = 0
        while j < len(toks):
            t, tt = toks[j], txt(s, toks[j])
            if depth == 0 and (tt in (',', ';', ')', ']', '}') or tt in ('end', 'local', 'return', 'if', 'for', 'while', 'until', 'else', 'elseif')):
                break
            if depth == 0 and j > first and t[3] != toks[j - 1][3] and t[0] in ('name', 'num', 'str') and (
                    toks[j - 1][0] in ('name', 'num', 'str') or txt(s, toks[j - 1]) in (')', ']', '}', 'true', 'false', 'nil')):
                break
            depth += (tt in ('(', '[', '{', 'function')) - (tt in (')', ']', '}', 'end'))
            j += 1
        s = '%sfunction(%s) return %s end%s' % (
            s[:toks[i][1]], s[toks[i][2]:toks[close][1]], s[toks[first][1]:toks[j - 1][2]], s[toks[j - 1][2]:])
        toks = tokenize(s)
    return s


def transpile_source(s, path='?'):
    if not NEEDS.search(s):
        return s
    try:
        s = fix_lambda(s)
        s = fix_const(s); s = fix_optional(s); s = fix_compound(s); s = fix_continue(s)
    except Exception as e:  # leave the file as is; LuaJIT will report the line
        sys.stderr.write('transpile: %s: %s\n' % (path, e))
    return s


if __name__ == '__main__':
    src, dst = sys.argv[1], sys.argv[2]
    if os.path.exists(dst): shutil.rmtree(dst)
    shutil.copytree(src, dst, symlinks=True)
    for root, _, fs in os.walk(dst):
        for f in fs:
            if f.endswith('.lua'):
                p = os.path.join(root, f)
                t = open(p, encoding='utf-8', errors='surrogateescape').read()
                o = transpile_source(t, p)
                if o != t: open(p, 'w', encoding='utf-8', errors='surrogateescape').write(o)
