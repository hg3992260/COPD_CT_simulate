from release16 import out,logs,package,install,time
while len(list(out.glob('new16_*/verified.json')))<6:
    if 'Traceback' in (logs/'suite16.err').read_text(encoding='utf8',errors='replace'):raise RuntimeError('Incomplete GUI checks')
    time.sleep(20)
package()
install()
