from phase_spectral import *
if __name__=='__main__':
    # Full-volume single acquisitions for the groups with contrast images only.
    deadline=time.time()+900
    while not (out/'EX.json').is_file() and time.time()<deadline:time.sleep(4)
    for pair in ['S01_7','S07_7','S08_7','S09_18']:
        k,j=pair.split('_')
        if (out/(pair+'.json')).exists():continue
        spawn(pair,spec(k,int(j)))
