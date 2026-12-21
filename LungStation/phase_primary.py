from phase_spectral import *
if __name__=='__main__':
    for pair in sys.argv[1:]:
        k,j=pair.split('_');j=int(j)
        if (out/(pair+'.json')).exists():continue
        spawn(pair,spec(k,j,wide=k=='S06'))
