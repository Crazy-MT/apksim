"""Generate both sides from the same NDK GLES3 header. Never resolve guest-provided names on macOS."""
import re
import sys
from pathlib import Path

header, out = map(Path, sys.argv[1:])
client = ['#include "client.h"']
host = ['#include "host.h"', 'static void dispatch(Command *cmd, unsigned char *payload) { switch(cmd->op) {']
def emit(ret, fn, params, op):
    args = [] if params == 'void' else params.split(', ')
    names = [re.search(r'(\w+)$', arg)[1] for arg in args]
    pointers = [n for n,arg in zip(names,args) if '*' in arg]
    call = names.copy()
    before, after, check, result = '', '', '', ''
    src, size, dst, count = 'NULL', '0', 'NULL', '0'
    def ptr(name, val):
        call[names.index(name)] = val
    def output(decl, expr='&answer', length='sizeof answer'):
        nonlocal before, check, result, dst, count
        before += decl+';'
        check += decl+';'
        result = f'reply({expr},{length});'
        dst,count=expr,length
    if ret in ('GLenum','GLint','GLuint','GLboolean'):
        output(ret+' answer=0')
        after='return answer;'
    if fn == 'glGetString':
        before='static GLubyte strings[5][512];require((name>=GL_VENDOR && name<=GL_EXTENSIONS)||name==GL_SHADING_LANGUAGE_VERSION);'
        dst,count='strings[name==GL_SHADING_LANGUAGE_VERSION?4:name-GL_VENDOR]','512'
        after='return strings[name==GL_SHADING_LANGUAGE_VERSION?4:name-GL_VENDOR];'
        check='require((name>=GL_VENDOR && name<=GL_EXTENSIONS)||name==GL_SHADING_LANGUAGE_VERSION); char text[512]={0};'
        result='if(name!=GL_EXTENSIONS && value) snprintf(text,sizeof text,"%s",value); reply(text,sizeof text);'
    elif fn=='glGetShaderPrecisionFormat':
        output('GLint answer[3]={0}','answer')
        ptr('range','answer')
        ptr('precision','answer+2')
        after='range[0]=answer[0];range[1]=answer[1];*precision=answer[2];'
    elif fn=='glGetInternalformativ':
        output('GLint answer[1024]={0}','answer')
        check+='require(bufSize>=0 && bufSize<=1024);'
        count='4*bufSize'
        result='reply(answer,4*bufSize);'
        ptr('params','answer')
        after='if(bufSize>0)memcpy(params,answer,4*bufSize);'
    elif fn == 'glShaderSource':
        before='''require(count>0 && count<1024);size_t total=0;
        for(int i=0;i<count;i++) total+=length && length[i]>=0?(size_t)length[i]:strlen(string[i]);
        require(total<LIMIT);char *code=malloc(total+1);size_t pos=0;
        for(int i=0;i<count;i++){size_t n=length && length[i]>=0?(size_t)length[i]:strlen(string[i]);memcpy(code+pos,string[i],n);pos+=n;}
        code[total]=0;'''
        src,size,after='code','total+1','free(code);'
        check='const char *code=shaderText((char*)payload);'
        call=['shader','1','&code','NULL']
    elif fn in ('glBindAttribLocation','glGetUniformLocation','glGetAttribLocation','glGetUniformBlockIndex'):
        src=pointers[0]
        size=f'strlen({src})+1'
        ptr(src,'(const char*)payload')
    elif fn.startswith(('glGen','glDelete')) and pointers and 'n' in names:
        before=check='require(n>=0 && n<=65536);'
        if fn.startswith('glGen'):
            dst,count=pointers[0],'n*4'
            check+='GLuint ids[65536]={0};'
            ptr(dst,'ids')
            result='reply(ids,n*4);'
        else:
            src,size=pointers[0],'n*4'
            check+='require(cmd->bytes==n*4);'
            ptr(src,'(GLuint*)payload')
    elif fn in ('glGetIntegerv','glGetProgramiv','glGetShaderiv','glGetActiveUniformBlockiv','glGetFramebufferAttachmentParameteriv','glGetRenderbufferParameteriv','glGetBufferParameteriv','glGetFloatv','glGetBooleanv'):
        typ={'glGetFloatv':'GLfloat','glGetBooleanv':'GLboolean'}.get(fn,'GLint')
        output(typ+' answer[1024]={0}','answer')
        ptr(pointers[0],'answer')
        count='16*sizeof(answer[0])'
        result='reply(answer,16*sizeof(answer[0]));'
        if fn=='glGetActiveUniformBlockiv':
            check+='require(pname!=GL_UNIFORM_BLOCK_ACTIVE_UNIFORM_INDICES);'
        if fn in ('glGetIntegerv','glGetFloatv','glGetBooleanv'):
            result='if(pname==GL_NUM_EXTENSIONS) answer[0]=0;'+result
            after='int n=(pname==GL_VIEWPORT||pname==GL_SCISSOR_BOX||pname==GL_COLOR_WRITEMASK||pname==GL_COLOR_CLEAR_VALUE)?4:(pname==GL_MAX_VIEWPORT_DIMS||pname==GL_DEPTH_RANGE||pname==GL_ALIASED_LINE_WIDTH_RANGE||pname==GL_ALIASED_POINT_SIZE_RANGE)?2:1;'
        else: after='int n=1;'
        after+=f'memcpy({pointers[0]},answer,n*sizeof(answer[0]));'
    elif fn in ('glGetActiveUniform','glGetActiveAttrib','glGetActiveUniformBlockName','glGetShaderInfoLog','glGetProgramInfoLog','glGetShaderSource'):
        output('struct {GLsizei len;GLint sz;GLenum kind;char text[16384];} answer={0}')
        check+='require(bufSize>=0 && bufSize<=16384);'
        count='12+bufSize'
        result='reply(&answer,12+bufSize);'
        ptr('length','&answer.len')
        if 'size' in names:
            ptr('size','&answer.sz')
            ptr('type','&answer.kind')
            after='if(size)*size=answer.sz;if(type)*type=answer.kind;'
        ptr(pointers[-1],'answer.text')
        after+=f'if(length)*length=answer.len;if(bufSize>0 && {pointers[-1]})memcpy({pointers[-1]},answer.text,bufSize);'
    elif fn in ('glBufferData','glBufferSubData'):
        src,size='data','size'
        check='require(size>=0 && size<=LIMIT && (cmd->bytes==size'+(' || !cmd->bytes' if fn=='glBufferData' else '')+'));'
        ptr('data','cmd->bytes ? payload : NULL')
    elif fn in ('glTexImage2D','glTexSubImage2D'):
        src,size='pixels','pixelsSize(width,height,format,type,unpack[cmd.context])'
        check='require(width>=0 && height>=0 && width<=8192 && height<=8192);'
        if fn=='glTexImage2D':check+='if(cmd->bytes)'
        check+='require(cmd->bytes==pixelsSize(width,height,format,type,unpack[cmd->context]));'
        ptr(src,'cmd->bytes ? payload : NULL')
    elif fn=='glReadPixels':
        dst,count='pixels','pixelsSize(width,height,format,type,1)'
        check='require(format==GL_RGBA && type==GL_UNSIGNED_BYTE);size_t bytes=pixelsSize(width,height,format,type,1);require(bytes<=LIMIT);memset(payload,0,bytes);'
        ptr(dst,'payload')
        result='reply(payload,bytes);'
    elif fn in ('glVertexAttribPointer','glDrawElements'):
        pointers=[]
        check='bound('+('GL_ARRAY_BUFFER_BINDING' if fn=='glVertexAttribPointer' else 'GL_ELEMENT_ARRAY_BUFFER_BINDING')+');'
    elif fn=='glBindBuffer':
        check='require(target!=GL_PIXEL_PACK_BUFFER && target!=GL_PIXEL_UNPACK_BUFFER || !buffer);'
    elif fn=='glPixelStorei':
        check='''if(pname==GL_UNPACK_ALIGNMENT || pname==GL_PACK_ALIGNMENT) {
            require(param==1 || param==2 || param==4 || param==8);
            if(pname==GL_UNPACK_ALIGNMENT)unpack[cmd->context]=param;
            else require(param<=4);
        }else require(param==0);'''
        before='if(pname==GL_UNPACK_ALIGNMENT)unpack[cmd.context]=param;'
    elif fn.startswith('glUniform') and pointers and re.match(r'glUniform(Matrix)?[1-4][if]v$',fn):
        n=int(fn[-3])**(2 if 'Matrix' in fn else 1)
        src,size=pointers[-1],f'(size_t)count*{4*n}'
        check=f'require(count>=0 && cmd->bytes=={size});'
        ptr(src,'(void*)payload')
    elif fn=='glFenceSync':
        before='uint64_t token=0;'
        check='GLsync answer;'
        result='uint64_t token=saveFence(answer);reply(&token,sizeof token);'
        dst,count,after='&token','sizeof token','return (GLsync)(uintptr_t)token;'
    elif fn=='glGetSynciv':
        output('struct { GLsizei length; GLint value; } answer={0}')
        ptr('length','&answer.length')
        ptr('values','&answer.value')
        ptr('bufSize','bufSize>1 ? 1 : bufSize')
        after='if(length)*length=answer.length;if(values && answer.length>0)*values=answer.value;'
    elif fn in ('glIsSync','glDeleteSync','glClientWaitSync','glWaitSync'):
        pass  # GLsync arguments are translated below.
    elif fn in ('glFlush','glFinish'):
        output('int answer=0')
    elif pointers or ret not in ('void','GLint','GLuint','GLenum','GLboolean') or 'GLsync' in params:
        client.append(f'{ret} {fn}({params})'+'{fprintf(stderr,"APKSim ANGLE unsupported: '+fn+'\\n");_exit(72);}')
        return
    client.append(f'{ret} {fn}({params})'+'{'+f'Command cmd=begin({op});')
    host.append(f'case {op}: '+'{if(debug)fprintf(stderr,"'+fn+'\\n");')
    for i,(arg,n) in enumerate(zip(args,names)):
        if n in pointers:continue
        field='f' if arg.startswith('GLfloat') else 'i'
        typ=arg[:-len(n)]
        client.append(f'cmd.a[{i}].{field}=({ "float" if field=="f" else "int64_t" }){n};')
        if typ.strip()=='GLsync':
            host.append(f'{arg}=lookupFence(cmd->a[{i}].i,{int(fn=="glDeleteSync")});')
        else:
            host.append(f'{arg}=({typ})cmd->a[{i}].{field};')
    if fn in ('glDrawElements','glDrawArrays'):
        result+='draws++;'
    client.append(before+f'request(&cmd,{src},{size},{dst},{count});'+after+'}')
    prefix='const GLubyte *value=' if fn=='glGetString' else 'answer=' if ret!='void' else ''
    host.append(check+prefix+f'GL({fn})('+','.join(call)+');'+result+'break;}')

for i,match in enumerate(re.findall(r'GL_APICALL (.*?)GL_APIENTRY (gl\w+) \((.+?)\);',header.read_text())):
    emit(match[0].strip(),match[1],match[2],i+1)
host.append('default: require(0); }}')
for part,lines in [('client',client),('host',host)]:
    (out/(part+'.c')).write_text('\n'.join(lines)+'\n')
